import io
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

import pytest
from flask import Flask

from tests.mobile_fixtures import build_fixture_db
from tests.pg import fresh_database_url
from trsm.db import get_connection
from trsm.mobile_api import create_mobile_blueprint
from trsm.mobile_api.appointment_file import template_csv
from trsm.mobile_api.nurse_access import SearchLimiter, grant, has_access, mask_display_name
from trsm.mobile_api.users import ensure_user

SECRET = "test-anahtari"
DENEME = {"ad_soyad": "Deneme Örnekoğlu", "dogum_tarihi": "1980-02-01", "cinsiyet": "Erkek"}


@pytest.fixture
def ctx():
    path = fresh_database_url()
    ids = build_fixture_db(path)
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(path, SECRET, today=lambda: date(2026, 11, 24)))
    with closing(get_connection(path)) as conn:
        for name in ("doktor", "doktor2", "hemsire", "admin"):
            ensure_user(conn, name, f"Demo {name}", "doktor" if name.startswith("doktor") else name, f"{name}-sifre")
    return app.test_client(), path, ids


def _login(client, name):
    response = client.post("/api/m/giris", json={"kullanici_adi": name, "sifre": f"{name}-sifre"})
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def _uid(path, name):
    with closing(get_connection(path)) as conn:
        return conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = %s", (name,)).fetchone()[0]


def _load_appointments(client, path):
    admin = _login(client, "admin")
    adi = client.put(f"/api/m/kullanicilar/{_uid(path, 'doktor')}/randevu-adi", headers=admin, json={"randevu_adi": "Demo Doktor"})
    assert adi.status_code == 200
    upload = client.post("/api/m/randevular", headers=admin, data={"dosya": (io.BytesIO(template_csv()), "r.csv")},
                         content_type="multipart/form-data")
    assert upload.status_code == 200 and upload.get_json()["eklenen"] == 3


def _find(client, headers, name, birth):
    return client.post("/api/m/hastalar/bul", headers=headers, json={"ad_soyad": name, "dogum_tarihi": birth})


def _archive_patient(path, name="Deneme Örnekoğlu", birth="01.02.1980"):
    with closing(get_connection(path)) as conn:
        hasta_id = conn.execute("INSERT INTO hasta (dosya_adi, dogum_tarihi) VALUES (%s, %s) RETURNING id", (name, birth)).fetchone()[0]
        conn.commit()
    return hasta_id


def _mobile_patient(path, name="Deneme Örnekoğlu", birth="01.02.1980"):
    with closing(get_connection(path)) as conn:
        hasta_id = conn.execute(
            "INSERT INTO hasta (dosya_adi, ad_soyad, dogum_tarihi) VALUES ('mobil:' || gen_random_uuid()::text, %s, %s) RETURNING id",
            (name, birth),
        ).fetchone()[0]
        conn.commit()
    return hasta_id


def test_hemsire_hasta_acinca_erisim_ve_randevu_doktoru(ctx):
    client, path, _ = ctx
    _load_appointments(client, path)
    headers = _login(client, "hemsire")
    response = client.post("/api/m/hastalar", json=DENEME, headers=headers)
    assert response.status_code == 201
    body = response.get_json()
    assert body["doktor"] == "Demo doktor" and body["ad"] == "De*** Ör***"
    listed = client.get("/api/m/hastalar", headers=headers).get_json()["hastalar"]
    assert [p["id"] for p in listed] == [body["id"]] and listed[0]["ad"] == "De*** Ör***"


def test_hemsire_listesi_klinik_alan_icermez(ctx):
    client, path, _ = ctx
    headers = _login(client, "hemsire")
    client.post("/api/m/hastalar", json=DENEME, headers=headers)
    listed = client.get("/api/m/hastalar", headers=headers).get_json()["hastalar"]
    assert set(listed[0]) == {"id", "ad", "cinsiyet", "yas"}


def test_randevusuz_hasta_atanmamis_doktor_null(ctx):
    client, _, _ = ctx
    response = client.post("/api/m/hastalar", json=DENEME, headers=_login(client, "hemsire"))
    assert response.status_code == 201 and response.get_json()["doktor"] is None
    unassigned = client.get("/api/m/atanmamis", headers=_login(client, "admin")).get_json()["hastalar"]
    assert [p["id"] for p in unassigned] == [response.get_json()["id"]]


def test_tam_eslesme_erisim_acar(ctx):
    client, path, _ = ctx
    hasta_id = _archive_patient(path)
    headers = _login(client, "hemsire")
    assert client.get("/api/m/hastalar", headers=headers).get_json()["hastalar"] == []
    body = _find(client, headers, "deneme ÖRNEKOĞLU", "1980-02-01").get_json()
    assert body["bulundu"] is True and body["hasta"]["id"] == hasta_id and body["hasta"]["ad"] == "De*** Ör***"
    assert [p["id"] for p in client.get("/api/m/hastalar", headers=headers).get_json()["hastalar"]] == [hasta_id]


def test_yarim_ad_ve_coklu_eslesme_bulunamaz(ctx):
    client, path, _ = ctx
    _archive_patient(path)
    headers = _login(client, "hemsire")
    assert _find(client, headers, "Deneme", "1980-02-01").get_json() == {"bulundu": False}
    assert _find(client, headers, "Deneme Örnekoğlu", "1981-02-01").get_json() == {"bulundu": False}
    assert _find(client, headers, "Deneme Örnekoğlu", "bozuk").get_json() == {"bulundu": False}
    _mobile_patient(path)  # aynı ad ve doğum tarihli ikinci hasta
    assert _find(client, headers, "Deneme Örnekoğlu", "1980-02-01").get_json() == {"bulundu": False}


def test_arama_siniri_429(ctx):
    client, _, _ = ctx
    headers = _login(client, "hemsire")
    statuses = [_find(client, headers, "Yok Kişi", "1980-02-01").status_code for _ in range(21)]
    assert statuses[:20] == [200] * 20 and statuses[20] == 429


def test_bul_iz_kaydinda_ad_yok(ctx):
    client, path, _ = ctx
    _archive_patient(path)
    _find(client, _login(client, "hemsire"), "Deneme Örnekoğlu", "1980-02-01")
    with closing(get_connection(path)) as conn:
        rows = conn.execute("SELECT ayrinti::text FROM islem_kaydi WHERE islem = 'hasta_bul'").fetchall()
    assert len(rows) == 1 and "Deneme" not in rows[0][0] and "true" in rows[0][0]


def test_yinelenen_hasta_gizli_adla_erisim_acar(ctx):
    client, _, _ = ctx
    created = client.post("/api/m/hastalar", json=DENEME, headers=_login(client, "doktor")).get_json()
    nurse = _login(client, "hemsire")
    duplicate = client.post("/api/m/hastalar", json=DENEME, headers=nurse)
    body = duplicate.get_json()
    assert duplicate.status_code == 409 and body["kod"] == "hasta_var"
    assert body["hasta_id"] == created["id"] and body["ad"] == "De*** Ör***" and body["doktor"] == "Demo doktor"
    assert [p["id"] for p in client.get("/api/m/hastalar", headers=nurse).get_json()["hastalar"]] == [created["id"]]


def test_doktor_baska_doktorun_hastasini_yinelenenle_ogrenemez(ctx):
    client, _, _ = ctx
    client.post("/api/m/hastalar", json=DENEME, headers=_login(client, "doktor2"))
    response = client.post("/api/m/hastalar", json=DENEME, headers=_login(client, "doktor"))
    assert response.status_code == 409 and response.get_json()["hasta_id"] is None


def test_doktor_hasta_acarsa_kendisine_atanir_ve_adi_acik(ctx):
    client, _, _ = ctx
    body = client.post("/api/m/hastalar", json=DENEME, headers=_login(client, "doktor")).get_json()
    assert body["ad"] == "Deneme Örnekoğlu" and body["doktor"] == "Demo doktor"


def test_erisim_8_saatte_biter(ctx):
    client, path, ids = ctx
    nurse = _uid(path, "hemsire")
    now = datetime.now(timezone.utc)
    with closing(get_connection(path)) as conn:
        grant(conn, nurse, ids["ayse"], "tam_eslesme", now - timedelta(hours=9))
        conn.commit()
        assert not has_access(conn, nurse, ids["ayse"], now)
        grant(conn, nurse, ids["ayse"], "tam_eslesme", now - timedelta(hours=7))  # 8 saatlik pencere yenilenir
        assert has_access(conn, nurse, ids["ayse"], now)
        conn.commit()
    assert [p["id"] for p in client.get("/api/m/hastalar", headers=_login(client, "hemsire")).get_json()["hastalar"]] == [ids["ayse"]]


def test_mask_display_name():
    assert mask_display_name("Ahmet Yılmaz") == "Ah*** Yı***"
    assert mask_display_name("Su Ak") == "S*** A***"
    assert mask_display_name("İsmail Işık") == "İs*** Iş***"


def test_search_limiter_pencere():
    limiter = SearchLimiter(max_calls=2, window_seconds=10)
    assert limiter.allow(1, 0) and limiter.allow(1, 1) and not limiter.allow(1, 2)
    assert limiter.allow(2, 2)  # başka kullanıcı etkilenmez
    assert limiter.allow(1, 11)  # pencere kayınca yeniden açılır


def test_doktor_bul_kullanamaz_403(ctx):
    client, _, _ = ctx
    assert _find(client, _login(client, "doktor"), "Yok Kişi", "1980-02-01").status_code == 403
