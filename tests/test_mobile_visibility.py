from contextlib import closing
from datetime import date

import pytest
from flask import Flask

from tests.mobile_fixtures import assign_for_tests, build_fixture_db
from tests.pg import fresh_database_url
from trsm.db import get_connection
from trsm.mobile_api import create_mobile_blueprint
from trsm.mobile_api.assignment import filter_candidates, visible_person_filter
from trsm.mobile_api.users import ensure_user

SECRET = "test-anahtari"


@pytest.fixture
def ctx():
    path = fresh_database_url()
    ids = build_fixture_db(path)
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(path, SECRET, today=lambda: date(2026, 11, 24)))
    with closing(get_connection(path)) as conn:
        for name in ("doktor", "doktor2", "hemsire", "admin"):
            ensure_user(conn, name, f"Demo {name}", "doktor" if name.startswith("doktor") else name, f"{name}-sifre")
        uid = {n: conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = %s", (n,)).fetchone()[0] for n in ("doktor", "doktor2")}
        assign_for_tests(conn, ids["ayse"], uid["doktor"])
        assign_for_tests(conn, ids["ismail"], uid["doktor2"])
        ids["belge"] = conn.execute(
            "INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi) VALUES (%s, NULL, 'a.pdf') RETURNING id", (ids["ismail"],)
        ).fetchone()[0]
        conn.commit()
    return app.test_client(), path, ids, uid


def _login(client, name):
    response = client.post("/api/m/giris", json={"kullanici_adi": name, "sifre": f"{name}-sifre"})
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def test_doktor_listede_yalniz_kendi_hastalarini_gorur(ctx):
    client, *_ = ctx
    names = lambda who: [p["ad"] for p in client.get("/api/m/hastalar", headers=_login(client, who)).get_json()["hastalar"]]
    assert names("doktor") == ["Ayşe Kaya"]
    assert names("doktor2") == ["İsmail Işık"]  # "Boş Dosya" sahiplenilmemiş: ikisi de göremez


@pytest.mark.parametrize("template", [
    "/api/m/hastalar/{ismail}", "/api/m/hastalar/{ismail}/notlar", "/api/m/hastalar/{ismail}/belgeler",
    "/api/m/belgeler/{belge}",
])
def test_baska_doktorun_hastasi_her_uc_noktada_404(ctx, template):
    client, _, ids, _ = ctx
    path = template.format(ismail=ids["ismail"], belge=ids["belge"])
    assert client.get(path, headers=_login(client, "doktor")).status_code == 404
    assert client.get(path, headers=_login(client, "doktor2")).status_code == 200


def test_sahiplenilmemis_arsiv_hastasi_404(ctx):
    client, _, ids, _ = ctx
    for who in ("doktor", "doktor2"):
        assert client.get(f"/api/m/hastalar/{ids['bos']}", headers=_login(client, who)).status_code == 404


def test_hemsire_dosya_ozet_403_ve_liste_bos(ctx):
    client, _, ids, _ = ctx
    headers = _login(client, "hemsire")
    for path in (f"/api/m/hastalar/{ids['ayse']}", f"/api/m/hastalar/{ids['ayse']}/notlar", "/api/m/ozet"):
        response = client.get(path, headers=headers)
        assert response.status_code == 403 and response.get_json()["kod"] == "yetki_yok"
    assert client.get("/api/m/hastalar", headers=headers).get_json() == {"hastalar": []}


def test_visible_person_filter(ctx):
    _, path, ids, uid = ctx
    with closing(get_connection(path)) as conn:
        assert visible_person_filter(conn, uid["doktor"], {}) == {ids["ayse"]}
        assert visible_person_filter(conn, None, {}) is None  # yalnız yerel geliştirme: oturum yok
        assert visible_person_filter(conn, uid["doktor"], {"TRSM_KISI_ANALIZI_TUMU": "1"}) is None


def test_filter_candidates():
    rows = [{"hasta_id": 1}, {"hasta_id": 2}]
    assert filter_candidates(rows, None) == rows
    assert filter_candidates(rows, {2}) == [{"hasta_id": 2}]
    assert filter_candidates(rows, set()) == []
