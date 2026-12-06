"""Mobil rapor kaydı. Örneklerin hepsi uydurmadır."""
from contextlib import closing
from datetime import date

import pytest

from tests.pg import fresh_database_url
from trsm.db import create_schema, get_connection
from trsm.mobile_api import report_record
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.patients import create_patient
from trsm.mobile_api.report_record import save_report

BUGUN = date(2026, 11, 11)


@pytest.fixture
def db():
    url = fresh_database_url()
    with closing(get_connection(url)) as connection:
        create_schema(connection)
        yield url, connection


@pytest.fixture
def conn(db):
    return db[1]


def _user(conn, name="doktor1"):
    user_id = conn.execute(
        "INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, olusturma_zamani) "
        "VALUES (%s, 'Deneme Doktor', 'doktor', 'x', 'x') RETURNING id", (name,)
    ).fetchone()[0]
    conn.commit()
    return user_id


def _patient(conn, ad="Ayşe Örnek"):
    return create_patient(conn, {"ad_soyad": ad, "dogum_tarihi": "1984-03-05", "cinsiyet": "Kadın"}, BUGUN)["id"]


def _seed_drug(conn, ad="Lustral"):
    sid = conn.execute("INSERT INTO ilac_sozluk (resmi_ad) VALUES (%s) RETURNING id", (ad,)).fetchone()[0]
    conn.execute("INSERT INTO ilac_varyasyon (ilac_sozluk_id, varyasyon) VALUES (%s, %s)", (sid, ad.lower()))
    conn.commit()


def _body(hasta_id, **extra):
    body = {
        "istek_kimligi": "istek-0001", "hasta_id": hasta_id, "form_kodu": "RH.FR.005",
        "onerilen_form_kodu": None, "rapor_tarihi": "2026-11-01",
        "sayfalar": ["12.03.2024 Lustral 50 mg başlandı, uykusuzluk"], "kimlik_onayi": True,
    }
    body.update(extra)
    return body


def _count(conn, sql, *params):
    return conn.execute(sql, params).fetchone()[0]


def test_001_rapor_tablolara_yazilir(conn):
    user_id, hasta_id = _user(conn), _patient(conn)
    sonuc = save_report(conn, _body(
        hasta_id, form_kodu="RH.FR.001",
        sayfalar=["MEVCUT DURUM uykusuz\nAMAÇ/HEDEF uyku düzeni", "SONUÇ uyku düzeldi"],
    ), user_id, BUGUN)
    belge_id = sonuc["belge_id"]
    assert conn.execute(
        "SELECT kaynak, form_kodu, ilk_sayfa, son_sayfa, tarih, kaydeden_kullanici_id, istek_kimligi, kaynak_dosya_adi "
        "FROM belge WHERE id = %s", (belge_id,)
    ).fetchone() == ("mobil", "RH.FR.001", 1, 2, "2026-11-01", user_id, "istek-0001", "mobil:istek-0001")
    assert _count(conn, "SELECT COUNT(*) FROM belge") == 1
    assert _count(conn, "SELECT COUNT(*) FROM belge_sayfa WHERE belge_id = %s AND tur_kaynagi = 'mobil_doktor'", belge_id) == 2
    assert _count(conn, "SELECT COUNT(*) FROM ham_satir h JOIN belge_sayfa s ON s.id = h.belge_sayfa_id "
                        "WHERE s.belge_id = %s", belge_id) >= 2
    assert _count(conn, "SELECT COUNT(*) FROM bakim_plani_satiri WHERE belge_id = %s", belge_id) >= 1
    assert _count(conn, "SELECT COUNT(*) FROM ziyaret WHERE belge_id = %s", belge_id) >= 1
    assert _count(conn, "SELECT COUNT(*) FROM ziyaret WHERE belge_id IS NULL") == 0
    assert sonuc["form_kodu"] == "RH.FR.001" and sonuc["form_adi"] == "Bakım Planı – Değerlendirme"
    assert sonuc["tablolar"]["bakim_plani_satiri"] >= 1 and sonuc["tablolar"]["belge_sayfa"] == 2
    assert sonuc["tekrar"] is False


def test_005_ilac_ve_semptom(conn):
    user_id, hasta_id = _user(conn), _patient(conn)
    _seed_drug(conn)
    sonuc = save_report(conn, _body(hasta_id), user_id, BUGUN)
    assert _count(conn, "SELECT COUNT(*) FROM ilac_kullanimi") >= 1
    assert conn.execute("SELECT tarih FROM ziyaret WHERE belge_id = %s", (sonuc["belge_id"],)).fetchall() == [("2024-03-12",)]
    assert sonuc["ilaclar"] == ["Lustral"]
    assert sonuc["semptom_sayisi"] == _count(conn, "SELECT COUNT(*) FROM semptom_kaydi")
    assert _count(conn, "SELECT COUNT(*) FROM hasta_takip_notu WHERE belge_id = %s", sonuc["belge_id"]) == 1
    # Belge tarihi rapor tarihidir, ziyaret tarihi değil.
    assert _count(conn, "SELECT tarih FROM belge WHERE id = %s", sonuc["belge_id"]) == "2026-11-01"


def test_diger_belge_yalniz_metin(conn):
    user_id, hasta_id = _user(conn), _patient(conn)
    sonuc = save_report(conn, _body(hasta_id, form_kodu="DIGER", sayfalar=["Serbest not\nikinci satır"]), user_id, BUGUN)
    belge_id = sonuc["belge_id"]
    assert _count(conn, "SELECT form_kodu FROM belge WHERE id = %s", belge_id) == "DIGER"
    assert sonuc["form_adi"] == "Diğer belge"
    assert _count(conn, "SELECT COUNT(*) FROM ham_satir") == 2
    for tablo in ("ziyaret", "hasta_takip_notu", "bakim_plani_satiri", "hasta_bilgi", "risk_cevabi",
                  "kilo_olcumu", "ev_ziyareti", "psikoegitim"):
        assert _count(conn, f"SELECT COUNT(*) FROM {tablo}") == 0, tablo
    assert sonuc["ilaclar"] == [] and sonuc["semptom_sayisi"] == 0


def test_004_risk_sorulari_hazirlanir(conn):
    user_id, hasta_id = _user(conn), _patient(conn)
    assert _count(conn, "SELECT COUNT(*) FROM risk_sorusu") == 0
    sonuc = save_report(conn, _body(hasta_id, form_kodu="RH.FR.004", sayfalar=["Kendine zarar verme düşüncesi HAYIR"]),
                        user_id, BUGUN)
    assert _count(conn, "SELECT COUNT(*) FROM risk_sorusu") > 0
    assert sonuc["form_kodu"] == "RH.FR.004"


def test_doktor_turu_degistirdi(conn):
    user_id, hasta_id = _user(conn), _patient(conn)
    ilk = save_report(conn, _body(hasta_id, onerilen_form_kodu="RH.FR.005", form_kodu="RH.FR.004",
                                  sayfalar=["Soru HAYIR"]), user_id, BUGUN)
    assert conn.execute("SELECT tur_belirleme, onerilen_form_kodu FROM belge WHERE id = %s",
                        (ilk["belge_id"],)).fetchone() == ("doktor_degistirdi", "RH.FR.005")
    ikinci = save_report(conn, _body(hasta_id, istek_kimligi="istek-0002", onerilen_form_kodu="RH.FR.005"),
                         user_id, BUGUN)
    assert conn.execute("SELECT tur_belirleme, onerilen_form_kodu FROM belge WHERE id = %s",
                        (ikinci["belge_id"],)).fetchone() == ("sistem_onayli", "RH.FR.005")


def _all_text_outside_identity(conn):
    """`hasta` ve `kullanici` dışındaki bütün metin sütunlarını birleştirir."""
    columns = conn.execute(
        """SELECT table_name, column_name FROM information_schema.columns
           WHERE table_schema = current_schema() AND data_type = 'text'
             AND table_name NOT IN ('hasta', 'kullanici')"""
    ).fetchall()
    parts = []
    for table, column in columns:
        parts += [str(v) for (v,) in conn.execute(f'SELECT "{column}" FROM "{table}"').fetchall() if v]
    return " ".join(parts)


@pytest.mark.parametrize("form_kodu", ["RH.FR.004", "RH.FR.005", "RH.FR.001", "DIGER"])
def test_kimlik_sizmaz(conn, form_kodu):
    user_id, hasta_id = _user(conn), _patient(conn, "Ayşe Örnek")
    sonuc = save_report(conn, _body(
        hasta_id, form_kodu=form_kodu,
        sayfalar=["Ayşe Örnek TC 10000000146 Tel 0532 111 22 33 HAYIR", "AYŞE ÖRNEK bugün geldi"],
    ), user_id, BUGUN)
    stored = _all_text_outside_identity(conn)
    for gizli in ("Ayşe", "AYŞE", "Örnek", "ÖRNEK", "10000000146", "0532"):
        assert gizli not in stored, gizli
    assert "bugün geldi" in stored
    assert sonuc["kayit_oncesi_temizlenen"].get("tc") == 1
    assert sonuc["kayit_oncesi_temizlenen"].get("ad", 0) >= 4


def test_ayni_istek_tek_belge(conn):
    user_id, hasta_id = _user(conn), _patient(conn)
    _seed_drug(conn)
    ilk = save_report(conn, _body(hasta_id), user_id, BUGUN)
    ikinci = save_report(conn, _body(hasta_id), user_id, BUGUN)
    assert _count(conn, "SELECT COUNT(*) FROM belge WHERE kaynak = 'mobil'") == 1
    assert ikinci["tekrar"] is True and ilk["tekrar"] is False
    assert ikinci["belge_id"] == ilk["belge_id"]
    # Tekrar cevabı veritabanından yeniden kurulur, şekli aynıdır.
    assert set(ikinci) == set(ilk)
    for alan in ("form_kodu", "form_adi", "tablolar", "ilaclar", "semptom_sayisi"):
        assert ikinci[alan] == ilk[alan], alan


def test_baska_kullanicinin_ayni_kimligi_yeni_istektir(conn):
    a, b, hasta_id = _user(conn, "a"), _user(conn, "b"), _patient(conn)
    ilk = save_report(conn, _body(hasta_id), a, BUGUN)
    ikinci = save_report(conn, _body(hasta_id, form_kodu="DIGER", sayfalar=["başka not"]), b, BUGUN)
    assert ikinci["tekrar"] is False and ikinci["belge_id"] != ilk["belge_id"]
    assert ikinci["form_kodu"] == "DIGER"
    assert conn.execute("SELECT kaydeden_kullanici_id, form_kodu FROM belge WHERE id = %s",
                        (ilk["belge_id"],)).fetchone() == (a, "RH.FR.005")
    assert _count(conn, "SELECT COUNT(*) FROM belge") == 2


def test_eszamanli_tekrar_var_olani_dondurur(db, monkeypatch):
    url, conn = db
    user_id, hasta_id = _user(conn), _patient(conn)
    gercek = report_record._find_existing
    calls = []

    def yarisan(cur, uid, data):
        calls.append(data["istek_kimligi"])
        if len(calls) == 1:
            # Arama ile yazma arasında AYNI istek (aynı hasta ve tür) başka bağlantıda belge açar.
            with closing(get_connection(url)) as other:
                other.execute(
                    "INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi, kaynak, kaydeden_kullanici_id, istek_kimligi) "
                    "VALUES (%s, %s, 'mobil:yaris', 'mobil', %s, %s)",
                    (data["hasta_id"], data["form_kodu"], uid, data["istek_kimligi"]))
                other.commit()
            return None
        return gercek(cur, uid, data)

    monkeypatch.setattr(report_record, "_find_existing", yarisan)
    sonuc = save_report(conn, _body(hasta_id), user_id, BUGUN)
    assert sonuc["tekrar"] is True and sonuc["form_kodu"] == _body(hasta_id)["form_kodu"]
    assert _count(conn, "SELECT COUNT(*) FROM belge") == 1
    assert _count(conn, "SELECT COUNT(*) FROM ziyaret") == 0


def test_hata_olursa_hicbir_sey_yazilmaz(conn, monkeypatch):
    user_id, hasta_id = _user(conn), _patient(conn)
    tablolar = ("belge", "belge_sayfa", "ziyaret", "ham_satir", "hasta_takip_notu")
    once = {t: _count(conn, f"SELECT COUNT(*) FROM {t}") for t in tablolar}

    def patla(*args, **kwargs):
        raise RuntimeError("deneme")

    monkeypatch.setattr(report_record, "extract_clinical", patla)
    with pytest.raises(RuntimeError):
        save_report(conn, _body(hasta_id), user_id, BUGUN)
    assert {t: _count(conn, f"SELECT COUNT(*) FROM {t}") for t in tablolar} == once


@pytest.mark.parametrize("degisiklik, kod", [
    ({"kimlik_onayi": False}, "onay_gerekli"),
    ({"kimlik_onayi": None}, "onay_gerekli"),
    ({"form_kodu": "RH.FR.999"}, "tur_gecersiz"),
    ({"form_kodu": None}, "tur_gecersiz"),
    ({"onerilen_form_kodu": "XYZ"}, "tur_gecersiz"),
    ({"form_kodu": []}, "tur_gecersiz"),
    ({"onerilen_form_kodu": {}}, "tur_gecersiz"),
    ({"hasta_id": 999999}, "hasta_yok"),
    ({"hasta_id": "1"}, "hasta_yok"),
    ({"sayfalar": ["x"] * 21}, "sayfa_gecersiz"),
    ({"sayfalar": []}, "sayfa_gecersiz"),
    ({"sayfalar": ["   "]}, "sayfa_gecersiz"),
    ({"sayfalar": ["x" * 20_001]}, "sayfa_gecersiz"),
    ({"sayfalar": ["x" * 19_000] * 6}, "sayfa_gecersiz"),
    ({"rapor_tarihi": "2026-11-12"}, "tarih_gecersiz"),
    ({"rapor_tarihi": "11.11.2026"}, "tarih_gecersiz"),
    ({"istek_kimligi": "kisa"}, "istek_gecersiz"),
    ({"istek_kimligi": "kötü kimlik!!"}, "istek_gecersiz"),
    ({"istek_kimligi": "a" * 65}, "istek_gecersiz"),
    ({"istek_kimligi": None}, "istek_gecersiz"),
])
def test_gecersiz_girdi(conn, degisiklik, kod):
    user_id, hasta_id = _user(conn), _patient(conn)
    with pytest.raises(RecordError) as hata:
        save_report(conn, {**_body(hasta_id), **degisiklik}, user_id, BUGUN)
    assert hata.value.code == kod
    assert "Ayşe" not in str(hata.value)
    assert _count(conn, "SELECT COUNT(*) FROM belge") == 0


def test_rapor_tarihi_yoksa_bugun(conn):
    user_id, hasta_id = _user(conn), _patient(conn)
    sonuc = save_report(conn, _body(hasta_id, rapor_tarihi=None, form_kodu="DIGER"), user_id, BUGUN)
    assert _count(conn, "SELECT tarih FROM belge WHERE id = %s", sonuc["belge_id"]) == "2026-11-11"


@pytest.mark.parametrize("form_kodu", ["RH.FR.005", "RH.FR.001"])
def test_yalniz_tarihli_sayfa_cokertmez(conn, form_kodu):
    # Yalnız tarih satırından oluşan sayfa satırsız kalmamalı (eskiden 500 hatası).
    user_id, hasta_id = _user(conn), _patient(conn)
    sonuc = save_report(conn, _body(hasta_id, form_kodu=form_kodu, sayfalar=["12.03.2024"]), user_id, BUGUN)
    assert sonuc["tablolar"]["belge_sayfa"] == 1
    assert sonuc["tablolar"]["ham_satir"] >= 1


def test_ayni_kimlik_baska_hasta_icin_reddedilir(conn):
    # Aynı istek kimliği farklı hasta/türle gelirse başka belgenin özeti dönmemeli, rapor sessizce kaybolmamalı.
    user_id = _user(conn)
    ilk_hasta, ikinci_hasta = _patient(conn), _patient(conn, ad="Mehmet Deneme")
    ilk = save_report(conn, _body(ilk_hasta), user_id, BUGUN)
    with pytest.raises(RecordError) as hata:
        save_report(conn, _body(ikinci_hasta), user_id, BUGUN)
    assert hata.value.code == "istek_cakismasi"
    with pytest.raises(RecordError) as hata:
        save_report(conn, _body(ilk_hasta, form_kodu="DIGER"), user_id, BUGUN)
    assert hata.value.code == "istek_cakismasi"
    assert _count(conn, "SELECT COUNT(*) FROM belge") == 1
    assert save_report(conn, _body(ilk_hasta), user_id, BUGUN)["belge_id"] == ilk["belge_id"]


def test_klinik_gunu_turkiye_saatine_gore():
    # Sunucu UTC'de olsa bile telefonun (Türkiye) günü kullanılır: 22:30 UTC = ertesi gün 01:30.
    from datetime import date, datetime, timezone

    from trsm.mobile_api.blueprint import clinic_today

    assert clinic_today(datetime(2026, 11, 11, 22, 30, tzinfo=timezone.utc)) == date(2026, 11, 12)
    assert clinic_today(datetime(2026, 11, 11, 20, 59, tzinfo=timezone.utc)) == date(2026, 11, 11)


def test_blueprint_varsayilan_gunu_klinik_gunu():
    import inspect

    from trsm.mobile_api.blueprint import clinic_today, create_mobile_blueprint

    assert inspect.signature(create_mobile_blueprint).parameters["today"].default is clinic_today
