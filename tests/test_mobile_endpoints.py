from contextlib import closing
from datetime import date

import pytest
from flask import Flask

from tests.mobile_fixtures import assign_for_tests, build_fixture_db
from tests.pg import fresh_database_url
from trsm.db import get_connection
from trsm.mobile_api import create_mobile_blueprint
from trsm.mobile_api.auth import issue_token, make_serializer
from trsm.mobile_api.users import ensure_user

SECRET = "test-anahtari"


@pytest.fixture
def ctx():
    path = fresh_database_url()
    ids = build_fixture_db(path)
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(
        path, SECRET, today=lambda: date(2026, 10, 12),
        status_extra=lambda: {"semptom_indeksi": True, "ollama": False},
    ))
    app.config["TRSM_TEST_DB"] = path
    with closing(get_connection(path)) as conn:
        for role in ("doktor", "hemsire", "admin"):
            ensure_user(conn, role, f"Demo {role}", role, f"{role}-sifre")
        doctor_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = 'doktor'").fetchone()[0]
        for key in ("ayse", "ismail", "bos"):
            assign_for_tests(conn, ids[key], doctor_id)
    return app.test_client(), ids


def _login(client, role):
    response = client.post("/api/m/giris", json={"kullanici_adi": role, "sifre": f"{role}-sifre"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def test_health_needs_no_token(ctx):
    client, _ = ctx
    assert client.get("/api/m/saglik").get_json() == {"durum": "ok"}


def test_login_success_and_me(ctx):
    client, _ = ctx
    response = client.post("/api/m/giris", json={"kullanici_adi": "doktor", "sifre": "doktor-sifre"})
    body = response.get_json()
    assert body["kullanici"] == {
        "id": 1, "kullanici_adi": "doktor", "ad_soyad": "Demo doktor", "rol": "doktor", "google_bagli": False, "google_eposta": None,
        "durum": "aktif", "randevu_adi": None,
    }
    me = client.get("/api/m/ben", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.get_json()["rol"] == "doktor"


@pytest.mark.parametrize("payload, status, kod", [
    ({"kullanici_adi": "doktor", "sifre": "yanlis"}, 401, "hatali_giris"),
    ({"kullanici_adi": "yok", "sifre": "x"}, 401, "hatali_giris"),
    ({"kullanici_adi": "doktor"}, 400, "eksik_bilgi"),
    (None, 400, "eksik_bilgi"),
])
def test_login_failures(ctx, payload, status, kod):
    client, _ = ctx
    response = client.post("/api/m/giris", json=payload) if payload is not None else client.post("/api/m/giris")
    assert response.status_code == status
    assert response.get_json()["kod"] == kod


def test_login_locks_after_repeated_failures(ctx):
    client, _ = ctx
    for _ in range(5):
        assert client.post("/api/m/giris", json={"kullanici_adi": "doktor", "sifre": "yanlis"}).status_code == 401
    response = client.post("/api/m/giris", json={"kullanici_adi": "doktor", "sifre": "doktor-sifre"})
    assert response.status_code == 429
    assert response.get_json()["kod"] == "giris_kilitli"


@pytest.mark.parametrize("header", [None, "Bearer bozuk", "Token x"])
def test_missing_or_bad_token_is_401(ctx, header):
    client, _ = ctx
    headers = {"Authorization": header} if header else {}
    response = client.get("/api/m/ben", headers=headers)
    assert response.status_code == 401
    assert response.get_json() == {"hata": "Oturum geçersiz ya da süresi doldu.", "kod": "oturum_gecersiz"}


def test_token_for_deleted_user_is_401(ctx):
    client, _ = ctx
    token = issue_token(make_serializer(SECRET), 999, 0)
    assert client.get("/api/m/ben", headers={"Authorization": f"Bearer {token}"}).status_code == 401


@pytest.mark.parametrize("role, path, status", [
    ("admin", "/api/m/ozet", 403),
    ("admin", "/api/m/hastalar", 403),
    ("admin", "/api/m/hastalar/1", 403),
    ("admin", "/api/m/hastalar/1/notlar", 403),
    ("doktor", "/api/m/sistem", 403),
    ("hemsire", "/api/m/kullanicilar", 403),
    ("hemsire", "/api/m/ozet", 403),
    ("hemsire", "/api/m/hastalar/1", 403),
    ("hemsire", "/api/m/hastalar/1/notlar", 403),
    ("hemsire", "/api/m/hastalar/1/belgeler", 403),
    ("doktor", "/api/m/ozet", 200),
    ("hemsire", "/api/m/hastalar", 200),
    ("admin", "/api/m/sistem", 200),
    ("admin", "/api/m/kullanicilar", 200),
])
def test_role_matrix(ctx, role, path, status):
    client, _ = ctx
    response = client.get(path, headers=_login(client, role))
    assert response.status_code == status
    if status == 403:
        assert response.get_json()["kod"] == "yetki_yok"


def test_clinical_payloads(ctx):
    client, ids = ctx
    headers = _login(client, "doktor")
    assert client.get("/api/m/ozet", headers=headers).get_json()["toplam_dosya"] == 3
    patients = client.get("/api/m/hastalar", headers=headers).get_json()["hastalar"]
    assert [p["ad"] for p in patients] == ["Ayşe Kaya", "Boş Dosya", "İsmail Işık"]
    detail = client.get(f"/api/m/hastalar/{ids['ayse']}", headers=headers).get_json()
    assert detail["dosya_no"] == "#0001"
    notes = client.get(f"/api/m/hastalar/{ids['ayse']}/notlar?limit=2", headers=headers).get_json()
    assert notes["sonraki"] == ids["v2"]
    rest = client.get(f"/api/m/hastalar/{ids['ayse']}/notlar?limit=2&once={notes['sonraki']}", headers=headers)
    assert rest.get_json()["sonraki"] is None


def test_unknown_patient_is_404(ctx):
    client, _ = ctx
    headers = _login(client, "doktor")
    assert client.get("/api/m/hastalar/999", headers=headers).get_json()["kod"] == "dosya_yok"
    assert client.get("/api/m/hastalar/999/notlar", headers=headers).status_code == 404


@pytest.mark.parametrize("query", ["once=abc", "limit=xyz"])
def test_notes_bad_params_are_400(ctx, query):
    client, ids = ctx
    response = client.get(f"/api/m/hastalar/{ids['ayse']}/notlar?{query}", headers=_login(client, "doktor"))
    assert response.status_code == 400


def test_notes_invalid_cursor_is_400(ctx):
    client, ids = ctx
    response = client.get(f"/api/m/hastalar/{ids['ayse']}/notlar?once={ids['v5']}", headers=_login(client, "doktor"))
    assert response.status_code == 400
    assert response.get_json()["kod"] == "gecersiz_imlec"


def test_limit_is_clamped(ctx):
    client, ids = ctx
    response = client.get(f"/api/m/hastalar/{ids['ayse']}/notlar?limit=0", headers=_login(client, "doktor"))
    assert len(response.get_json()["notlar"]) == 1


def test_admin_payloads(ctx):
    client, _ = ctx
    headers = _login(client, "admin")
    system = client.get("/api/m/sistem", headers=headers).get_json()
    assert system["tablolar"]["kullanici"] == 3
    assert system["semptom_indeksi"] is True and system["ollama"] is False
    users = client.get("/api/m/kullanicilar", headers=headers).get_json()["kullanicilar"]
    assert [u["rol"] for u in users] == ["doktor", "hemsire", "admin"]
    assert all("sifre_hash" not in u for u in users)


HUGE = "99999999999999999999"


@pytest.mark.parametrize("path, status, kod", [
    (f"/api/m/hastalar/1/notlar?once={HUGE}", 400, "gecersiz_parametre"),
    (f"/api/m/hastalar/1/notlar?once=0", 400, "gecersiz_imlec"),
    (f"/api/m/hastalar/{HUGE}", 404, "dosya_yok"),
    (f"/api/m/hastalar/{HUGE}/notlar", 404, "dosya_yok"),
])
def test_out_of_range_ids_are_client_errors_not_500(ctx, path, status, kod):
    client, _ = ctx
    response = client.get(path, headers=_login(client, "doktor"))
    assert response.status_code == status
    assert response.get_json()["kod"] == kod


@pytest.mark.parametrize("body", [[1], "metin", 5, None])
def test_login_with_non_object_json_is_400(ctx, body):
    client, _ = ctx
    response = client.post("/api/m/giris", json=body)
    assert response.status_code == 400
    assert response.get_json()["kod"] == "eksik_bilgi"


# --- Yeni rapor akışı (uydurma hasta ve metinler) ---

YENI_HASTA = {"ad_soyad": "Deniz Örnekoğlu", "dogum_tarihi": "1984-03-05", "cinsiyet": "Kadın"}
SAYFA_001 = "MEVCUT DURUM uykusuz\nAMAÇ/HEDEF uyku düzeni"


def _rapor(hasta_id, **extra):
    body = {"istek_kimligi": "istek-0001-abcd", "hasta_id": hasta_id, "form_kodu": "RH.FR.001",
            "onerilen_form_kodu": "RH.FR.001", "sayfalar": [SAYFA_001, SAYFA_001], "kimlik_onayi": True}
    body.update(extra)
    return body


def _yeni_hasta(client, headers):
    response = client.post("/api/m/hastalar", json=YENI_HASTA, headers=headers)
    assert response.status_code == 201
    return response.get_json()["id"]


def test_hasta_olustur_ve_listede_adiyla(ctx):
    client, _ = ctx
    headers = _login(client, "doktor")
    hasta_id = _yeni_hasta(client, headers)
    adlar = [h["ad"] for h in client.get("/api/m/hastalar", headers=headers).get_json()["hastalar"]]
    assert "Deniz Örnekoğlu" in adlar
    tekrar = client.post("/api/m/hastalar", json=YENI_HASTA, headers=headers)
    assert tekrar.status_code == 409
    assert tekrar.get_json()["kod"] == "hasta_var"
    assert tekrar.get_json()["hasta_id"] == hasta_id
    assert "Deniz" not in tekrar.get_json()["hata"]
    detay = client.get(f"/api/m/hastalar/{hasta_id}", headers=headers).get_json()
    assert detay["ad"] == "Deniz Örnekoğlu"


def test_hasta_olustur_gecersiz_400(ctx):
    client, _ = ctx
    response = client.post("/api/m/hastalar", json={**YENI_HASTA, "ad_soyad": "Tek"},
                           headers=_login(client, "doktor"))
    assert response.status_code == 400
    assert response.get_json()["kod"] == "ad_gecersiz"


def test_tur_onerisi_ucu(ctx):
    client, _ = ctx
    path = client.application.config["TRSM_TEST_DB"]
    with closing(get_connection(path)) as conn:
        once = conn.execute("SELECT COUNT(*) FROM belge").fetchone()[0]
    response = client.post("/api/m/rapor/tur-onerisi", json={"sayfalar": ["RH.FR.006 EV ZİYARETİ"]},
                           headers=_login(client, "doktor"))
    assert response.status_code == 200
    body = response.get_json()
    assert body["form_kodu"] == "RH.FR.006"
    assert body["form_adi"] == "Ev Ziyareti"
    assert body["kaynak"] == "ocr_kod"
    with closing(get_connection(path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM belge").fetchone()[0] == once
    bos = client.post("/api/m/rapor/tur-onerisi", json={"sayfalar": []}, headers=_login(client, "doktor"))
    assert bos.status_code == 400


def test_rapor_kaydet_ve_belgelerde_gor(ctx):
    client, _ = ctx
    headers = _login(client, "doktor")
    hasta_id = _yeni_hasta(client, headers)
    kayit = client.post("/api/m/raporlar", json=_rapor(hasta_id), headers=headers)
    assert kayit.status_code == 201
    belge_id = kayit.get_json()["belge_id"]
    belgeler = client.get(f"/api/m/hastalar/{hasta_id}/belgeler", headers=headers).get_json()["belgeler"]
    assert belgeler[0] == {"id": belge_id, "form_kodu": "RH.FR.001", "form_adi": "Bakım Planı – Değerlendirme",
                           "tarih": "2026-10-12", "sayfa_sayisi": 2, "kaynak": "mobil"}
    detay = client.get(f"/api/m/belgeler/{belge_id}", headers=headers).get_json()
    assert detay["hasta_id"] == hasta_id
    assert detay["form_adi"] == "Bakım Planı – Değerlendirme"
    assert [s["sayfa_no"] for s in detay["sayfalar"]] == [1, 2]
    assert "uykusuz" in detay["sayfalar"][0]["metin"]


def test_rapor_kaydet_tekrar_200(ctx):
    client, _ = ctx
    headers = _login(client, "doktor")
    hasta_id = _yeni_hasta(client, headers)
    ilk = client.post("/api/m/raporlar", json=_rapor(hasta_id), headers=headers)
    ikinci = client.post("/api/m/raporlar", json=_rapor(hasta_id), headers=headers)
    assert ilk.status_code == 201
    assert ikinci.status_code == 200
    assert ikinci.get_json()["tekrar"] is True
    assert ikinci.get_json()["belge_id"] == ilk.get_json()["belge_id"]


def test_hemsire_raporu_gelen_kutusuna_gider_ve_doktor_onaylar(ctx):
    client, _ = ctx
    nurse, doctor = _login(client, "hemsire"), _login(client, "doktor")
    created = client.post("/api/m/hastalar", json=YENI_HASTA, headers=nurse)
    patient_id = created.get_json()["id"]
    path = client.application.config["TRSM_TEST_DB"]
    with closing(get_connection(path)) as conn:
        doctor_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi='doktor'").fetchone()[0]
        assign_for_tests(conn, patient_id, doctor_id)
    response = client.post("/api/m/raporlar", json=_rapor(patient_id), headers=nurse)
    assert response.status_code == 202
    assert client.get("/api/m/gelen-kutusu", headers=doctor).get_json()["raporlar"]
    pending_id = response.get_json()["bekleyen_id"]
    assert client.post(f"/api/m/gelen-kutusu/{pending_id}/onayla", json={"kimlik_onayi": True}, headers=doctor).status_code == 201
    with closing(get_connection(path)) as conn:
        assert conn.execute("SELECT durum FROM bekleyen_rapor WHERE id=%s", (pending_id,)).fetchone()[0] == "onaylandi"
        assert conn.execute("SELECT gonderen_kullanici_id FROM belge WHERE kaynak='mobil'").fetchone()[0] == 2


def test_hemşire_gönderilenler_metni_döndürmez(ctx):
    client, _ = ctx
    nurse = _login(client, "hemsire")
    patient_id = _yeni_hasta(client, nurse)
    response = client.post("/api/m/raporlar", json=_rapor(patient_id), headers=nurse)
    assert response.status_code == 202
    sent = client.get("/api/m/gonderdiklerim", headers=nurse).get_json()
    assert "sayfalar" not in str(sent) and "uykusuz" not in str(sent)


def test_hemsire_ayni_istek_kimligini_baska_hasta_icin_kullanamaz(ctx):
    client, _ = ctx; nurse = _login(client, "hemsire")
    one = client.post("/api/m/hastalar", json=YENI_HASTA, headers=nurse).get_json()["id"]
    two = client.post("/api/m/hastalar", json={**YENI_HASTA, "ad_soyad": "Başka Örnek"}, headers=nurse).get_json()["id"]
    assert client.post("/api/m/raporlar", json=_rapor(one), headers=nurse).status_code == 202
    response = client.post("/api/m/raporlar", json=_rapor(two), headers=nurse)
    assert (response.status_code, response.get_json()["kod"]) == (400, "istek_cakismasi")


def test_gelen_kutusu_onayinda_nesne_olmayan_govde_400(ctx):
    client, _ = ctx; nurse, doctor = _login(client, "hemsire"), _login(client, "doktor")
    patient = client.post("/api/m/hastalar", json=YENI_HASTA, headers=nurse).get_json()["id"]
    path = client.application.config["TRSM_TEST_DB"]
    with closing(get_connection(path)) as conn:
        doctor_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi='doktor'").fetchone()[0]
        assign_for_tests(conn, patient, doctor_id)
    pending = client.post("/api/m/raporlar", json=_rapor(patient), headers=nurse).get_json()["bekleyen_id"]
    response = client.post(f"/api/m/gelen-kutusu/{pending}/onayla", json=["invalid"], headers=doctor)
    assert response.status_code == 400


def test_karar_verilmis_hemsire_raporu_tekrar_gonderilince_bekliyor_demez(ctx):
    client, _ = ctx; nurse, doctor = _login(client, "hemsire"), _login(client, "doktor")
    patient = client.post("/api/m/hastalar", json=YENI_HASTA, headers=nurse).get_json()["id"]
    path = client.application.config["TRSM_TEST_DB"]
    with closing(get_connection(path)) as conn:
        doctor_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi='doktor'").fetchone()[0]
        assign_for_tests(conn, patient, doctor_id)
    payload = _rapor(patient)
    sent = client.post("/api/m/raporlar", json=payload, headers=nurse)
    pending = sent.get_json()["bekleyen_id"]
    assert client.post(f"/api/m/gelen-kutusu/{pending}/reddet", json={}, headers=doctor).status_code == 200
    retry = client.post("/api/m/raporlar", json=payload, headers=nurse)
    assert retry.status_code == 409
    assert retry.get_json()["kod"] == "zaten_karar_verildi"


def test_onay_anahtari_belgeyle_cakissa_bekleyen_satir_yine_kapanir(ctx):
    client, _ = ctx; nurse, doctor = _login(client, "hemsire"), _login(client, "doktor")
    patient = client.post("/api/m/hastalar", json=YENI_HASTA, headers=nurse).get_json()["id"]
    path = client.application.config["TRSM_TEST_DB"]
    with closing(get_connection(path)) as conn:
        doctor_id = conn.execute("SELECT id FROM kullanici WHERE kullanici_adi='doktor'").fetchone()[0]
        assign_for_tests(conn, patient, doctor_id)
    payload = _rapor(patient)
    pending = client.post("/api/m/raporlar", json=payload, headers=nurse).get_json()["bekleyen_id"]
    collision = client.post("/api/m/raporlar", json=_rapor(patient, istek_kimligi=f"onay-{pending:08d}"), headers=doctor)
    assert collision.status_code == 201
    approved = client.post(f"/api/m/gelen-kutusu/{pending}/onayla", json={"kimlik_onayi": True}, headers=doctor)
    assert approved.status_code == 201
    with closing(get_connection(path)) as conn:
        assert conn.execute("SELECT durum FROM bekleyen_rapor WHERE id=%s", (pending,)).fetchone()[0] == "onaylandi"


def test_rapor_gecersiz_400_404(ctx):
    client, _ = ctx
    headers = _login(client, "doktor")
    hasta_id = _yeni_hasta(client, headers)
    yok = client.post("/api/m/raporlar", json=_rapor(999999), headers=headers)
    assert (yok.status_code, yok.get_json()["kod"]) == (400, "hasta_yok")
    tur = client.post("/api/m/raporlar", json=_rapor(hasta_id, form_kodu="X"), headers=headers)
    assert (tur.status_code, tur.get_json()["kod"]) == (400, "tur_gecersiz")
    assert client.get("/api/m/belgeler/999999", headers=headers).status_code == 404
    assert client.get("/api/m/hastalar/999999/belgeler", headers=headers).status_code == 404


def test_arsiv_belgesi_turu_belirsiz_listelenir(ctx):
    client, ids = ctx
    path = client.application.config["TRSM_TEST_DB"]
    hasta_id = ids["ayse"]
    with closing(get_connection(path)) as conn:
        conn.execute("INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi, tarih) VALUES (%s, NULL, 'a.pdf', '2020-01-01')",
                     (hasta_id,))
        conn.commit()
    belgeler = client.get(f"/api/m/hastalar/{hasta_id}/belgeler", headers=_login(client, "doktor")).get_json()["belgeler"]
    assert belgeler[-1]["form_adi"] == "Türü belirsiz"
    assert belgeler[-1]["kaynak"] == "excel"
    assert belgeler[-1]["sayfa_sayisi"] == 0


def test_anonim_uc_kaldirildi(ctx):
    client, _ = ctx
    assert client.post("/api/m/kayit/anonim", json={}, headers=_login(client, "doktor")).status_code == 404


def test_admin_rapor_kaydedemez(ctx):
    client, _ = ctx
    headers = _login(client, "admin")
    assert client.post("/api/m/raporlar", json=_rapor(1), headers=headers).status_code == 403
    assert client.post("/api/m/hastalar", json=YENI_HASTA, headers=headers).status_code == 403


def test_hasta_olustur_buyuk_istek_413(ctx):
    client, _ = ctx
    body = {**YENI_HASTA, "ad_soyad": "Ad " + "x" * (600 * 1024)}
    response = client.post("/api/m/hastalar", json=body, headers=_login(client, "doktor"))
    assert response.status_code == 413
