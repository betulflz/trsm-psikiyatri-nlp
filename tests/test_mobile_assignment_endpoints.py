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
from trsm.mobile_api.assignment import assign, current_doctor
from trsm.mobile_api.users import ensure_user

SECRET = "test-anahtari"
ROLES = ("doktor", "doktor2", "hemsire", "admin")


@pytest.fixture
def ctx():
    path = fresh_database_url()
    ids = build_fixture_db(path)
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(path, SECRET, today=lambda: date(2026, 11, 24)))
    with closing(get_connection(path)) as conn:
        for name in ROLES:
            ensure_user(conn, name, f"Demo {name}", "doktor" if name.startswith("doktor") else name, f"{name}-sifre")
    return app.test_client(), path, ids


def _login(client, name):
    response = client.post("/api/m/giris", json={"kullanici_adi": name, "sifre": f"{name}-sifre"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def _uid(path, name):
    with closing(get_connection(path)) as conn:
        return conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = %s", (name,)).fetchone()[0]


def _give(path, hasta_id, doctor_name):
    with closing(get_connection(path)) as conn:
        assign(conn, hasta_id, _uid(path, doctor_name), "admin_atadi", _uid(path, "admin"))
        conn.commit()


def _upload(client, headers, data, name="r.csv"):
    return client.post("/api/m/randevular", headers=headers, data={"dosya": (io.BytesIO(data), name)},
                       content_type="multipart/form-data")


def _set_randevu_adi(client, path, doctor, value):
    return client.put(f"/api/m/kullanicilar/{_uid(path, doctor)}/randevu-adi", headers=_login(client, "admin"),
                      json={"randevu_adi": value})


def test_admin_randevu_yukler_ve_sayilari_alir(ctx):
    client, path, _ = ctx
    assert _set_randevu_adi(client, path, "doktor", "Demo Doktor").status_code == 200
    response = _upload(client, _login(client, "admin"), template_csv())
    assert response.status_code == 200
    body = response.get_json()
    assert body["eklenen"] == 3 and body["taninmayan_doktor"] == 0
    assert body["bulunan_sutunlar"]["doktor"] == "Hekim"


@pytest.mark.parametrize("name", ["doktor", "hemsire"])
def test_randevu_yukleme_admin_disina_403(ctx, name):
    client, _, _ = ctx
    assert _upload(client, _login(client, name), template_csv()).status_code == 403


def test_baslik_bulunamazsa_400_ve_adaylar(ctx):
    client, _, _ = ctx
    response = _upload(client, _login(client, "admin"), "Hasta Adı;Tarih\nDeneme Örnekoğlu;24.11.2026".encode())
    assert response.status_code == 400
    body = response.get_json()
    assert body["kod"] == "baslik_bulunamadi" and body["adaylar"] == ["Hasta Adı", "Tarih"] and body["eksik"] == ["doktor"]


def test_dosya_alani_zorunlu(ctx):
    client, _, _ = ctx
    response = client.post("/api/m/randevular", headers=_login(client, "admin"), data={}, content_type="multipart/form-data")
    assert response.status_code == 400 and response.get_json()["kod"] == "dosya_gerekli"


def test_sablon_indirilir(ctx):
    client, _, _ = ctx
    headers = _login(client, "admin")
    for kind in ("csv", "xlsx"):
        response = client.get(f"/api/m/randevular/sablon?bicim={kind}", headers=headers)
        assert response.status_code == 200
        assert f"randevu_sablonu.{kind}" in response.headers["Content-Disposition"]
    assert client.get("/api/m/randevular/sablon?bicim=pdf", headers=headers).status_code == 400


def test_doktor_kendi_hastasini_devreder(ctx):
    client, path, ids = ctx
    _give(path, ids["ayse"], "doktor")
    response = client.put(f"/api/m/hastalar/{ids['ayse']}/doktor", headers=_login(client, "doktor"),
                          json={"doktor_id": _uid(path, "doktor2")})
    assert response.status_code == 200 and response.get_json()["doktor_adi"] == "Demo doktor2"
    with closing(get_connection(path)) as conn:
        assert current_doctor(conn, ids["ayse"]) == _uid(path, "doktor2")
        assert conn.execute("SELECT atama_sekli FROM hasta_doktor WHERE bitis IS NULL").fetchone()[0] == "degistirildi"


@pytest.mark.xfail(strict=True, reason="Task 6: doktor görünürlüğü")
def test_devirden_sonra_eski_doktor_goremez(ctx):
    client, path, ids = ctx
    _give(path, ids["ayse"], "doktor")
    headers = _login(client, "doktor")
    client.put(f"/api/m/hastalar/{ids['ayse']}/doktor", headers=headers, json={"doktor_id": _uid(path, "doktor2")})
    assert client.get(f"/api/m/hastalar/{ids['ayse']}", headers=headers).status_code == 404


def test_baska_doktorun_hastasini_devredemez_404(ctx):
    client, path, ids = ctx
    _give(path, ids["ayse"], "doktor2")
    headers = _login(client, "doktor")
    body = {"doktor_id": _uid(path, "doktor")}
    assert client.put(f"/api/m/hastalar/{ids['ayse']}/doktor", headers=headers, json=body).status_code == 404
    # doktoru olmayan (arşiv) hasta da başka bir doktor için 404
    assert client.put(f"/api/m/hastalar/{ids['ismail']}/doktor", headers=headers, json=body).status_code == 404


def test_hemsire_doktor_degistiremez_ve_listeyi_goremez(ctx):
    client, path, ids = ctx
    headers = _login(client, "hemsire")
    assert client.put(f"/api/m/hastalar/{ids['ayse']}/doktor", headers=headers, json={"doktor_id": 1}).status_code == 403
    assert client.get("/api/m/doktorlar", headers=headers).status_code == 403


def test_gecersiz_hedef_doktor_400(ctx):
    client, path, ids = ctx
    _give(path, ids["ayse"], "doktor")
    response = client.put(f"/api/m/hastalar/{ids['ayse']}/doktor", headers=_login(client, "doktor"),
                          json={"doktor_id": _uid(path, "hemsire")})
    assert response.status_code == 400 and response.get_json()["kod"] == "doktor_gecersiz"


def test_admin_atanmamis_hastayi_atar(ctx):
    client, path, ids = ctx
    now = datetime.now(timezone.utc)
    with closing(get_connection(path)) as conn:
        conn.execute(
            "INSERT INTO hemsire_erisim (hemsire_id, hasta_id, baslangic, bitis, neden) VALUES (%s, %s, %s, %s, 'hasta_acti')",
            (_uid(path, "hemsire"), ids["ayse"], now.isoformat(timespec="seconds"),
             (now + timedelta(hours=8)).isoformat(timespec="seconds")),
        )
        conn.commit()
    headers = _login(client, "admin")
    listed = client.get("/api/m/atanmamis", headers=headers).get_json()["hastalar"]
    assert [h["id"] for h in listed] == [ids["ayse"]] and listed[0]["ad"] == "Ayşe Kaya" and listed[0]["dogum_tarihi"] == "1989-01-07"
    response = client.put(f"/api/m/hastalar/{ids['ayse']}/doktor", headers=headers, json={"doktor_id": _uid(path, "doktor")})
    assert response.status_code == 200
    assert client.get("/api/m/atanmamis", headers=headers).get_json()["hastalar"] == []
    with closing(get_connection(path)) as conn:
        assert conn.execute("SELECT atama_sekli FROM hasta_doktor WHERE bitis IS NULL").fetchone()[0] == "admin_atadi"


def test_atanmamis_yalniz_admin_gorur(ctx):
    client, _, _ = ctx
    for name in ("doktor", "hemsire"):
        assert client.get("/api/m/atanmamis", headers=_login(client, name)).status_code == 403


def test_randevu_adi_yalniz_doktora_ve_tekil(ctx):
    client, path, _ = ctx
    assert _set_randevu_adi(client, path, "hemsire", "Demo Kişi").status_code == 400
    assert _set_randevu_adi(client, path, "doktor", "Uzm. Dr. Demo Doktor").status_code == 200
    assert _set_randevu_adi(client, path, "doktor2", "DEMO DOKTOR").status_code == 409  # unvan/harf farkı yok sayılır
    assert _set_randevu_adi(client, path, "doktor2", "Dr.").status_code == 400  # unvan silinince boş kalır
    assert _set_randevu_adi(client, path, "doktor", None).status_code == 200
    assert _set_randevu_adi(client, path, "doktor2", "Demo Doktor").status_code == 200


def test_admin_oturumu_kapatir(ctx):
    client, path, _ = ctx
    nurse = _login(client, "hemsire")
    assert client.get("/api/m/ben", headers=nurse).status_code == 200
    response = client.post(f"/api/m/kullanicilar/{_uid(path, 'hemsire')}/oturumu-kapat", headers=_login(client, "admin"))
    assert response.status_code == 200
    assert client.get("/api/m/ben", headers=nurse).status_code == 401
    with closing(get_connection(path)) as conn:
        assert conn.execute("SELECT count(*) FROM islem_kaydi WHERE islem = 'oturum_kapatildi'").fetchone()[0] == 1
