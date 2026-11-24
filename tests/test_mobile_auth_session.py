import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

import pytest
from flask import Flask
from itsdangerous import TimestampSigner

from tests.mobile_fixtures import build_fixture_db
from tests.pg import fresh_database_url
from trsm.db import get_connection
from trsm.mobile_api import create_mobile_blueprint
from trsm.mobile_api.audit import log_action
from trsm.mobile_api.auth import make_serializer
from trsm.mobile_api.users import ensure_user

SECRET = "test-anahtari"


@pytest.fixture
def ctx():
    path = fresh_database_url()
    ids = build_fixture_db(path)
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(path, SECRET, today=lambda: date(2026, 11, 24)))
    with closing(get_connection(path)) as conn:
        for role in ("doktor", "hemsire", "admin"):
            ensure_user(conn, role, f"Demo {role}", role, f"{role}-sifre")
    return app.test_client(), path, ids


def _login(client, role):
    response = client.post("/api/m/giris", json={"kullanici_adi": role, "sifre": f"{role}-sifre"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def _user_id(path, role):
    with closing(get_connection(path)) as conn:
        return conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = %s", (role,)).fetchone()[0]


def _now():
    return datetime.now(timezone.utc)


def test_cikistan_sonra_eski_token_401(ctx):
    client, _, _ = ctx
    headers = _login(client, "doktor")
    assert client.get("/api/m/ben", headers=headers).status_code == 200
    assert client.post("/api/m/cikis", headers=headers).status_code == 200
    assert client.get("/api/m/ben", headers=headers).status_code == 401


def test_cikis_hemsire_erisimini_kapatir(ctx):
    client, path, ids = ctx
    headers = _login(client, "hemsire")
    nurse = _user_id(path, "hemsire")
    with closing(get_connection(path)) as conn:
        conn.execute(
            "INSERT INTO hemsire_erisim (hemsire_id, hasta_id, baslangic, bitis, neden) VALUES (%s, %s, %s, %s, 'hasta_acti')",
            (nurse, ids["ayse"], _now().isoformat(timespec="seconds"), (_now() + timedelta(hours=8)).isoformat(timespec="seconds")),
        )
        conn.commit()
    assert client.post("/api/m/cikis", headers=headers).status_code == 200
    with closing(get_connection(path)) as conn:
        bitis = conn.execute("SELECT bitis FROM hemsire_erisim WHERE hemsire_id = %s", (nurse,)).fetchone()[0]
    assert bitis <= _now().isoformat(timespec="seconds")


def _old_token(path, role, hours, with_version=True):
    serializer = make_serializer(SECRET)
    payload = {"uid": _user_id(path, role)}
    if with_version:
        payload["sv"] = 0
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TimestampSigner, "get_timestamp", lambda self: int(time.time()) - hours * 3600)
        return {"Authorization": "Bearer " + serializer.dumps(payload)}


def test_hemsire_tokeni_8_saatte_doluyor(ctx):
    client, path, _ = ctx
    assert client.get("/api/m/ben", headers=_old_token(path, "hemsire", 9)).status_code == 401
    assert client.get("/api/m/ben", headers=_old_token(path, "hemsire", 7)).status_code == 200
    assert client.get("/api/m/ben", headers=_old_token(path, "doktor", 9)).status_code == 200


def test_eski_bicim_token_reddedilir(ctx):
    client, path, _ = ctx
    assert client.get("/api/m/ben", headers=_old_token(path, "doktor", 0, with_version=False)).status_code == 401


def test_log_action_bilinmeyen_islem(ctx):
    _, path, _ = ctx
    with closing(get_connection(path)) as conn:
        with pytest.raises(ValueError):
            log_action(conn, None, "uydurma")


def test_cikis_iz_kaydina_yazilir(ctx):
    client, path, _ = ctx
    client.post("/api/m/cikis", headers=_login(client, "doktor"))
    with closing(get_connection(path)) as conn:
        rows = conn.execute("SELECT kullanici_id, hasta_id FROM islem_kaydi WHERE islem = 'cikis'").fetchall()
    assert rows == [(_user_id(path, "doktor"), None)]
