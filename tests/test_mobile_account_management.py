"""Şifre değiştirme, yönetici şifre sıfırlama, rol/durum yönetimi."""
from contextlib import closing
from datetime import date

import pytest
from flask import Flask

from tests.mobile_fixtures import build_fixture_db
from tests.pg import fresh_database_url
from trsm.db import get_connection
from trsm.mobile_api import create_mobile_blueprint
from trsm.mobile_api.users import create_google_user, decide, ensure_user

SECRET = "test-anahtari"


@pytest.fixture
def ctx():
    path = fresh_database_url()
    build_fixture_db(path)
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(path, SECRET, today=lambda: date(2026, 12, 3)))
    with closing(get_connection(path)) as conn:
        for role in ("doktor", "hemsire", "admin"):
            ensure_user(conn, role, f"Demo {role}", role, f"{role}-sifre")
    return app.test_client(), path


def _login(client, user, password=None):
    response = client.post("/api/m/giris", json={"kullanici_adi": user, "sifre": password or f"{user}-sifre"})
    assert response.status_code == 200, response.get_json()
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def _uid(path, name):
    with closing(get_connection(path)) as conn:
        return conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = %s", (name,)).fetchone()[0]


def test_change_password_happy_path_returns_working_token_and_kills_old(ctx):
    client, _ = ctx
    old = _login(client, "doktor")
    r = client.post("/api/m/sifre-degistir", headers=old, json={"eski_sifre": "doktor-sifre", "yeni_sifre": "yepyeni-sifre-1"})
    assert r.status_code == 200
    new = {"Authorization": f"Bearer {r.get_json()['token']}"}
    assert client.get("/api/m/ben", headers=new).status_code == 200
    assert client.get("/api/m/ben", headers=old).status_code == 401
    assert client.post("/api/m/giris", json={"kullanici_adi": "doktor", "sifre": "doktor-sifre"}).status_code == 401
    assert client.post("/api/m/giris", json={"kullanici_adi": "doktor", "sifre": "yepyeni-sifre-1"}).status_code == 200


@pytest.mark.parametrize("body,status,code", [
    ({"eski_sifre": "yanlis", "yeni_sifre": "yepyeni-sifre-1"}, 400, "eski_sifre_hatali"),
    ({"eski_sifre": "doktor-sifre", "yeni_sifre": "kisa"}, 400, "sifre_gecersiz"),
    ({"eski_sifre": "doktor-sifre"}, 400, "sifre_gecersiz"),
    ({"eski_sifre": "doktor-sifre", "yeni_sifre": "doktor-sifre"}, 400, "sifre_ayni"),
])
def test_change_password_rejections(ctx, body, status, code):
    client, _ = ctx
    r = client.post("/api/m/sifre-degistir", headers=_login(client, "doktor"), json=body)
    assert r.status_code == status and r.get_json()["kod"] == code


def test_change_password_requires_login_and_locks_after_repeated_wrong_old(ctx):
    client, _ = ctx
    assert client.post("/api/m/sifre-degistir", json={}).status_code == 401
    headers = _login(client, "doktor")
    codes = [client.post("/api/m/sifre-degistir", headers=headers,
                         json={"eski_sifre": "x" * 9, "yeni_sifre": "yepyeni-sifre-1"}).status_code for _ in range(7)]
    assert 429 in codes


def test_admin_reset_password_logs_target_out_and_new_password_works(ctx):
    client, path = ctx
    doc = _login(client, "doktor")
    admin = _login(client, "admin")
    target = _uid(path, "doktor")
    assert client.post(f"/api/m/kullanicilar/{target}/sifre-sifirla", headers=admin, json={"yeni_sifre": "gecici-sifre-9"}).status_code == 200
    assert client.get("/api/m/ben", headers=doc).status_code == 401
    assert client.post("/api/m/giris", json={"kullanici_adi": "doktor", "sifre": "gecici-sifre-9"}).status_code == 200


def test_reset_password_admin_only_and_validates(ctx):
    client, path = ctx
    target = _uid(path, "hemsire")
    assert client.post(f"/api/m/kullanicilar/{target}/sifre-sifirla", headers=_login(client, "doktor"), json={"yeni_sifre": "gecici-sifre-9"}).status_code == 403
    admin = _login(client, "admin")
    assert client.post(f"/api/m/kullanicilar/{target}/sifre-sifirla", headers=admin, json={"yeni_sifre": "kisa"}).status_code == 400
    assert client.post("/api/m/kullanicilar/99999/sifre-sifirla", headers=admin, json={"yeni_sifre": "gecici-sifre-9"}).status_code == 404


def test_reset_password_refused_for_pending_account(ctx):
    client, path = ctx
    with closing(get_connection(path)) as conn:
        pending = create_google_user(conn, "yeni@gmail.com", "sub-9", "Yeni Kişi", "doktor")
    r = client.post(f"/api/m/kullanicilar/{pending['id']}/sifre-sifirla", headers=_login(client, "admin"), json={"yeni_sifre": "gecici-sifre-9"})
    assert r.status_code == 409


def test_change_role_nurse_to_doctor_and_session_dropped(ctx):
    client, path = ctx
    nurse = _login(client, "hemsire")
    target = _uid(path, "hemsire")
    r = client.post(f"/api/m/kullanicilar/{target}/rol", headers=_login(client, "admin"), json={"rol": "doktor"})
    assert r.status_code == 200 and r.get_json()["rol"] == "doktor"
    assert client.get("/api/m/ben", headers=nurse).status_code == 401


def test_change_role_validation_self_and_doctor_with_patients(ctx):
    client, path = ctx
    admin = _login(client, "admin")
    assert client.post(f"/api/m/kullanicilar/{_uid(path, 'admin')}/rol", headers=admin, json={"rol": "doktor"}).status_code == 409
    assert client.post(f"/api/m/kullanicilar/{_uid(path, 'hemsire')}/rol", headers=admin, json={"rol": "patron"}).status_code == 400
    doctor = _uid(path, "doktor")
    with closing(get_connection(path)) as conn:
        hasta = conn.execute("SELECT id FROM hasta LIMIT 1").fetchone()[0]
        conn.execute("INSERT INTO hasta_doktor (hasta_id, doktor_id, baslangic, atama_sekli) VALUES (%s, %s, '2026-12-03T00:00:00+00:00', 'admin_atadi')", (hasta, doctor))
        conn.commit()
    r = client.post(f"/api/m/kullanicilar/{doctor}/rol", headers=admin, json={"rol": "hemsire"})
    assert r.status_code == 409 and r.get_json()["kod"] == "hastalari_var"
    assert client.post(f"/api/m/kullanicilar/{_uid(path, 'hemsire')}/rol", headers=_login(client, "doktor"), json={"rol": "doktor"}).status_code == 403


def test_close_and_reopen_account(ctx):
    client, path = ctx
    nurse = _login(client, "hemsire")
    admin = _login(client, "admin")
    target = _uid(path, "hemsire")
    r = client.post(f"/api/m/kullanicilar/{target}/durum", headers=admin, json={"durum": "kapali"})
    assert r.status_code == 200 and r.get_json()["durum"] == "kapali"
    assert client.get("/api/m/ben", headers=nurse).status_code == 401
    assert client.post("/api/m/giris", json={"kullanici_adi": "hemsire", "sifre": "hemsire-sifre"}).status_code == 401
    assert client.post(f"/api/m/kullanicilar/{target}/durum", headers=admin, json={"durum": "aktif"}).status_code == 200
    assert client.post("/api/m/giris", json={"kullanici_adi": "hemsire", "sifre": "hemsire-sifre"}).status_code == 200


def test_status_transitions_guarded(ctx):
    client, path = ctx
    admin = _login(client, "admin")
    assert client.post(f"/api/m/kullanicilar/{_uid(path, 'admin')}/durum", headers=admin, json={"durum": "kapali"}).status_code == 409
    assert client.post(f"/api/m/kullanicilar/{_uid(path, 'doktor')}/durum", headers=admin, json={"durum": "bekliyor"}).status_code == 409
    assert client.post(f"/api/m/kullanicilar/{_uid(path, 'doktor')}/durum", headers=admin, json={"durum": "sacma"}).status_code == 400
    assert client.post(f"/api/m/kullanicilar/{_uid(path, 'doktor')}/durum", headers=_login(client, "doktor"), json={"durum": "kapali"}).status_code == 403


def test_rejected_application_can_be_put_back_to_pending_then_approved(ctx):
    client, path = ctx
    admin = _login(client, "admin")
    with closing(get_connection(path)) as conn:
        pending = create_google_user(conn, "ret@gmail.com", "sub-r", "Reddedilen Kişi", "hemsire")
        decide(conn, pending["id"], _uid(path, "admin"), False)
        conn.commit()
    uid = pending["id"]
    r = client.post(f"/api/m/kullanicilar/{uid}/durum", headers=admin, json={"durum": "bekliyor"})
    assert r.status_code == 200 and r.get_json()["durum"] == "bekliyor"
    assert client.post(f"/api/m/kullanicilar/{uid}/onayla", headers=admin, json={"rol": "hemsire"}).status_code == 200
