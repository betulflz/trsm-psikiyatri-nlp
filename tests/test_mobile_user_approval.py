import pytest

from tests.pg import fresh_connection
from trsm.db import create_schema
from trsm.mobile_api.users import (
    authenticate, create_google_user, decide, ensure_user, find_by_google_sub, link_google, list_pending,
)


def _conn():
    conn = fresh_connection()
    create_schema(conn)
    return conn


def _admin(conn):
    ensure_user(conn, "admin", "Demo Admin", "admin", "admin-sifre")
    return conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = 'admin'").fetchone()[0]


def test_create_google_user_is_pending_and_cannot_login():
    conn = _conn()
    user = create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Veli", "doktor")
    assert user["durum"] == "bekliyor" and user["rol_talebi"] == "doktor" and user["google_eposta"] == "ali@gmail.com"
    for password in ("x", "", "ali", "sub-1"):
        assert authenticate(conn, user["kullanici_adi"], password) is None


def test_username_collision_gets_suffix():
    conn = _conn()
    first = create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Bir", "doktor")
    second = create_google_user(conn, "ali@gmail.com", "sub-2", "Ali İki", "hemsire")
    third = create_google_user(conn, "ali@gmail.com", "sub-3", "Ali Üç", "hemsire")
    assert [first["kullanici_adi"], second["kullanici_adi"], third["kullanici_adi"]] == ["ali", "ali-2", "ali-3"]


def test_decide_approve_sets_role_and_actor():
    conn = _conn()
    admin_id = _admin(conn)
    user = create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Veli", "doktor")
    approved = decide(conn, user["id"], admin_id, True, rol="hemsire")
    assert approved["durum"] == "aktif" and approved["rol"] == "hemsire"
    row = conn.execute("SELECT onaylayan_id, onay_zamani FROM kullanici WHERE id = %s", (user["id"],)).fetchone()
    assert row[0] == admin_id and row[1]
    assert find_by_google_sub(conn, "sub-1")["id"] == user["id"]
    assert authenticate(conn, approved["kullanici_adi"], "x") is None  # şifresi yok


def test_decide_defaults_to_requested_role():
    conn = _conn()
    admin_id = _admin(conn)
    user = create_google_user(conn, "z@gmail.com", "sub-9", "Zeynep Kaya", "hemsire")
    assert decide(conn, user["id"], admin_id, True)["rol"] == "hemsire"


def test_decide_only_from_pending():
    conn = _conn()
    admin_id = _admin(conn)
    user = create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Veli", "doktor")
    assert decide(conn, user["id"], admin_id, False)["durum"] == "reddedildi"
    assert decide(conn, user["id"], admin_id, True, rol="doktor") is None
    assert find_by_google_sub(conn, "sub-1")["durum"] == "reddedildi"
    assert decide(conn, 9999, admin_id, True) is None


def test_decide_rejects_unknown_role():
    conn = _conn()
    admin_id = _admin(conn)
    user = create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Veli", "doktor")
    with pytest.raises(ValueError):
        decide(conn, user["id"], admin_id, True, rol="yonetmen")
    assert find_by_google_sub(conn, "sub-1")["durum"] == "bekliyor"


def test_list_pending_oldest_first_and_only_pending():
    conn = _conn()
    admin_id = _admin(conn)
    a = create_google_user(conn, "a@gmail.com", "s-a", "A Bir", "doktor")
    b = create_google_user(conn, "b@gmail.com", "s-b", "B İki", "doktor")
    decide(conn, a["id"], admin_id, False)
    assert [u["id"] for u in list_pending(conn)] == [b["id"]]


def test_link_google_refuses_sub_used_elsewhere():
    conn = _conn()
    create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Veli", "doktor")
    ensure_user(conn, "doktor", "Demo Doktor", "doktor", "x")
    doctor_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = 'doktor'").fetchone()[0]
    assert link_google(conn, doctor_id, "sub-1", "baska@gmail.com") is False
    assert link_google(conn, doctor_id, "sub-2", "baska@gmail.com") is True
    assert find_by_google_sub(conn, "sub-2")["id"] == doctor_id


def test_existing_users_stay_active():
    conn = _conn()
    ensure_user(conn, "doktor", "Demo Doktor", "doktor", "sifre")
    assert authenticate(conn, "doktor", "sifre")["durum"] == "aktif"


# --- Yönetici uç noktaları ve bekleyen hesabın kapsamı ---------------------------------------------
from contextlib import closing
from datetime import date

from flask import Flask

from tests.mobile_fixtures import build_fixture_db
from tests.pg import fresh_database_url
from trsm.db import get_connection
from trsm.mobile_api import create_mobile_blueprint
from trsm.mobile_api.assignment import assign
from trsm.mobile_api.auth import issue_token, make_serializer
from trsm.mobile_api.errors import RecordError

SECRET = "test-anahtari"


@pytest.fixture
def api():
    path = fresh_database_url()
    build_fixture_db(path)
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(path, SECRET, today=lambda: date(2026, 10, 12)))
    with closing(get_connection(path)) as conn:
        for role in ("doktor", "admin"):
            ensure_user(conn, role, f"Demo {role}", role, f"{role}-sifre")
        pending = create_google_user(conn, "yeni@gmail.com", "sub-y", "Yeni Doktor", "doktor")
    return app.test_client(), path, pending


def _login(client, role):
    r = client.post("/api/m/giris", json={"kullanici_adi": role, "sifre": f"{role}-sifre"})
    return {"Authorization": f"Bearer {r.get_json()['token']}"}


def _token_for(path, user_id):
    with closing(get_connection(path)) as conn:
        version = conn.execute("SELECT oturum_surumu FROM kullanici WHERE id = %s", (user_id,)).fetchone()[0]
    return {"Authorization": f"Bearer {issue_token(make_serializer(SECRET), user_id, version)}"}


def test_only_admin_can_decide(api):
    client, _, pending = api
    for path in ("onayla", "reddet"):
        r = client.post(f"/api/m/kullanicilar/{pending['id']}/{path}", json={"rol": "doktor"}, headers=_login(client, "doktor"))
        assert r.status_code == 403
    assert client.post(f"/api/m/kullanicilar/{pending['id']}/onayla", json={"rol": "doktor"}).status_code == 401


def test_approve_makes_account_usable_with_chosen_role(api):
    client, path, pending = api
    assert client.get("/api/m/ben", headers=_token_for(path, pending["id"])).status_code == 401  # henüz bekliyor
    r = client.post(f"/api/m/kullanicilar/{pending['id']}/onayla", json={"rol": "hemsire"}, headers=_login(client, "admin"))
    assert r.status_code == 200 and r.get_json()["durum"] == "aktif" and r.get_json()["rol"] == "hemsire"
    me = client.get("/api/m/ben", headers=_token_for(path, pending["id"]))
    assert me.status_code == 200 and me.get_json()["rol"] == "hemsire"


def test_approve_without_body_uses_requested_role(api):
    client, _, pending = api
    r = client.post(f"/api/m/kullanicilar/{pending['id']}/onayla", json={}, headers=_login(client, "admin"))
    assert r.status_code == 200 and r.get_json()["rol"] == "doktor"


def test_reject_blocks_login(api):
    client, path, pending = api
    r = client.post(f"/api/m/kullanicilar/{pending['id']}/reddet", headers=_login(client, "admin"))
    assert r.status_code == 200 and r.get_json()["durum"] == "reddedildi"
    assert client.get("/api/m/ben", headers=_token_for(path, pending["id"])).status_code == 401


def test_decide_non_pending_returns_409_and_bad_input_errors(api):
    client, _, pending = api
    admin = _login(client, "admin")
    assert client.post(f"/api/m/kullanicilar/{pending['id']}/onayla", json={"rol": "yonetmen"}, headers=admin).status_code == 400
    assert client.post(f"/api/m/kullanicilar/{pending['id']}/reddet", headers=admin).status_code == 200
    assert client.post(f"/api/m/kullanicilar/{pending['id']}/onayla", json={"rol": "doktor"}, headers=admin).status_code == 409
    assert client.post(f"/api/m/kullanicilar/{pending['id']}/reddet", headers=admin).status_code == 409
    assert client.post("/api/m/kullanicilar/9999/onayla", json={"rol": "doktor"}, headers=admin).status_code == 404


def test_user_list_has_pending_count_and_status_fields(api):
    client, _, pending = api
    body = client.get("/api/m/kullanicilar", headers=_login(client, "admin")).get_json()
    assert body["bekleyen_sayisi"] == 1
    row = next(u for u in body["kullanicilar"] if u["id"] == pending["id"])
    assert row["durum"] == "bekliyor" and row["rol_talebi"] == "doktor" and row["google_eposta"] == "yeni@gmail.com"
    client.post(f"/api/m/kullanicilar/{pending['id']}/reddet", headers=_login(client, "admin"))
    assert client.get("/api/m/kullanicilar", headers=_login(client, "admin")).get_json()["bekleyen_sayisi"] == 0


def test_decisions_are_audited(api):
    client, path, pending = api
    client.post(f"/api/m/kullanicilar/{pending['id']}/onayla", json={"rol": "doktor"}, headers=_login(client, "admin"))
    with closing(get_connection(path)) as conn:
        rows = conn.execute("SELECT islem, ayrinti FROM islem_kaydi WHERE islem = 'kullanici_onayladi'").fetchall()
    assert len(rows) == 1 and rows[0][1] == {"kullanici_id": pending["id"], "rol": "doktor"}


def test_pending_doctor_absent_from_doctor_list_and_cannot_be_assigned(api):
    client, path, pending = api
    doctors = client.get("/api/m/doktorlar", headers=_login(client, "admin")).get_json()["doktorlar"]
    assert pending["id"] not in [d["id"] for d in doctors]
    with closing(get_connection(path)) as conn:
        hasta = conn.execute("SELECT id FROM hasta LIMIT 1").fetchone()[0]
        admin_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = 'admin'").fetchone()[0]
        with pytest.raises(RecordError):
            assign(conn, hasta, pending["id"], "admin_atadi", admin_id)
        decide(conn, pending["id"], admin_id, True, rol="doktor")
        conn.commit()
    doctors = client.get("/api/m/doktorlar", headers=_login(client, "admin")).get_json()["doktorlar"]
    assert pending["id"] in [d["id"] for d in doctors]


def test_pending_doctor_is_not_matched_by_appointment_name(api):
    from trsm.mobile_api.appointment_file import AppointmentRow, ParseResult, fold_doctor_name
    from trsm.mobile_api.assignment import store_appointments
    from trsm.mobile_api.patients import _fold_name
    _, path, pending = api
    with closing(get_connection(path)) as conn:
        admin_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = 'admin'").fetchone()[0]
        conn.execute("UPDATE kullanici SET randevu_adi = 'Yeni Doktor' WHERE id = %s", (pending["id"],))
        conn.commit()
        parsed = ParseResult(rows=[AppointmentRow(_fold_name("Deneme Hasta"), None, fold_doctor_name("Yeni Doktor"), date(2026, 10, 12))])
        summary = store_appointments(conn, parsed, admin_id, date(2026, 10, 12))
    assert summary["taninmayan_doktor"] == 1 and summary["eklenen"] == 0


def test_decide_does_not_commit_so_callers_can_log_in_the_same_transaction():
    conn = _conn()
    admin_id = _admin(conn)
    user = create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Veli", "doktor")
    decide(conn, user["id"], admin_id, True, rol="doktor")
    conn.rollback()
    assert find_by_google_sub(conn, "sub-1")["durum"] == "bekliyor"


def test_decide_is_atomic_against_a_concurrent_decision(monkeypatch):
    from trsm.mobile_api import users as users_module
    conn = _conn()
    admin_id = _admin(conn)
    user = create_google_user(conn, "ali@gmail.com", "sub-1", "Ali Veli", "doktor")
    stale = dict(users_module.get_user(conn, user["id"]))            # karar okunurken hâlâ "bekliyor"
    conn.execute("UPDATE kullanici SET durum = 'reddedildi' WHERE id = %s", (user["id"],))   # başka yönetici reddetti
    monkeypatch.setattr(users_module, "get_user", lambda c, uid: stale)
    assert decide(conn, user["id"], admin_id, True, rol="doktor") is None
    assert conn.execute("SELECT durum FROM kullanici WHERE id = %s", (user["id"],)).fetchone()[0] == "reddedildi"


def test_status_change_and_audit_record_land_together(api, monkeypatch):
    client, path, pending = api
    from trsm.mobile_api import blueprint

    def boom(*args, **kwargs):
        raise RuntimeError("iz kaydı yazılamadı")

    monkeypatch.setattr(blueprint, "log_action", boom)
    client.application.testing = False
    r = client.post(f"/api/m/kullanicilar/{pending['id']}/onayla", json={"rol": "doktor"}, headers=_login(client, "admin"))
    assert r.status_code == 500
    with closing(get_connection(path)) as conn:
        assert conn.execute("SELECT durum FROM kullanici WHERE id = %s", (pending["id"],)).fetchone()[0] == "bekliyor"
