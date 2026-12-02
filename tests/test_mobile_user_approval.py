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
