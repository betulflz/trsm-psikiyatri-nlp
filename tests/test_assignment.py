import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from tests.pg import fresh_connection
from trsm.db import create_schema
from trsm.mobile_api.appointment_file import AppointmentRow, ParseResult, fold_doctor_name
from trsm.mobile_api.assignment import (
    apply_appointment, assign, can_view_patient, current_doctor, find_appointment, store_appointments,
    unassigned_patient_ids,
)
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.patients import _fold_name

TODAY = date(2026, 11, 24)
NOW = "2026-11-24T10:00:00+00:00"


@pytest.fixture
def db():
    with fresh_connection() as conn:
        create_schema(conn)
        users = {}
        for key, rol, randevu_adi in (
            ("d1", "doktor", "Uzm. Dr. Demo Bir"), ("d2", "doktor", "Demo İki"),
            ("n", "hemsire", None), ("a", "admin", None),
        ):
            users[key] = conn.execute(
                """INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, olusturma_zamani, randevu_adi)
                   VALUES (%s, %s, %s, 'x', %s, %s) RETURNING id""",
                (key, f"Demo {key}", rol, NOW, randevu_adi),
            ).fetchone()[0]
        conn.commit()
        yield conn, users


def _patient(conn, name="Deneme Örnekoğlu", birth="01.02.1980", archive=False):
    return conn.execute(
        "INSERT INTO hasta (dosya_adi, ad_soyad, dogum_tarihi) VALUES (%s, %s, %s) RETURNING id",
        (name if archive else f"mobil:{uuid.uuid4().hex}", None if archive else name, birth),
    ).fetchone()[0]


def _store(conn, users, rows, today=TODAY):
    """rows: (ad, doktor_metni, randevu_günü | None, doğum | None)."""
    parsed = ParseResult(rows=[
        AppointmentRow(_fold_name(ad), dogum, fold_doctor_name(doktor), gun) for ad, doktor, gun, dogum in rows
    ])
    result = store_appointments(conn, parsed, users["a"], today)
    conn.commit()
    return result


def _nurse_access(conn, users, hasta):
    conn.execute(
        "INSERT INTO hemsire_erisim (hemsire_id, hasta_id, baslangic, bitis, neden) VALUES (%s, %s, %s, %s, 'hasta_acti')",
        (users["n"], hasta, datetime.now(timezone.utc).isoformat(timespec="seconds"),
         (datetime.now(timezone.utc) + timedelta(hours=8)).isoformat(timespec="seconds")),
    )
    conn.commit()


def _actor(users, key="n", rol="hemsire"):
    return {"id": users[key], "rol": rol}


def test_tek_eslesmede_randevu_doktoru_atanir(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, date(1980, 2, 1))])
    hasta = _patient(conn)
    assert apply_appointment(conn, hasta, _actor(users), TODAY) == users["d1"]
    assert conn.execute("SELECT atama_sekli FROM hasta_doktor WHERE hasta_id = %s", (hasta,)).fetchone()[0] == "randevu"
    assert conn.execute("SELECT hasta_id FROM randevu").fetchone()[0] == hasta


def test_buyuk_harfli_randevu_adi_eslesir(db):
    conn, users = db
    _store(conn, users, [("İSMAİL IŞIK", "Demo Bir", TODAY, None)])
    hasta = _patient(conn, "ismail ışık")
    assert apply_appointment(conn, hasta, _actor(users), TODAY) == users["d1"]


def test_dunku_randevu_eslesir_onceki_gun_eslesmez(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY - timedelta(days=1), None)])
    hasta = _patient(conn)
    assert find_appointment(conn, hasta, TODAY) is not None
    assert find_appointment(conn, hasta, TODAY + timedelta(days=1)) is None  # randevu 2 gün önce kalır


def test_bugunku_randevu_dunkune_tercih_edilir(db):
    conn, users = db
    _store(conn, users, [
        ("Deneme Örnekoğlu", "Demo Bir", TODAY - timedelta(days=1), None),
        ("Deneme Örnekoğlu", "Demo İki", TODAY, None),
    ])
    hasta = _patient(conn)
    assert find_appointment(conn, hasta, TODAY)[1] == users["d2"]


def test_dogum_tarihi_uyusmazsa_eslesmez(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, date(1980, 2, 1))])
    assert find_appointment(conn, _patient(conn, birth="01.02.1981"), TODAY) is None
    assert find_appointment(conn, _patient(conn, birth=None), TODAY) is None


def test_iki_farkli_doktorla_ayni_ad_atanmamis_kalir(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, None), ("Deneme Örnekoğlu", "Demo İki", TODAY, None)])
    hasta = _patient(conn)
    assert apply_appointment(conn, hasta, _actor(users), TODAY) is None
    assert current_doctor(conn, hasta) is None


def test_ayni_doktorla_iki_randevu_eslesir(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, None), ("Deneme Örnekoğlu", "Demo Bir", TODAY, None)])
    assert apply_appointment(conn, _patient(conn), _actor(users), TODAY) == users["d1"]


def test_doktor_acarsa_randevusuz_hasta_kendisine(db):
    conn, users = db
    hasta = _patient(conn)
    assert apply_appointment(conn, hasta, _actor(users, "d2", "doktor"), TODAY) == users["d2"]
    assert conn.execute("SELECT atama_sekli FROM hasta_doktor").fetchone()[0] == "doktor_acti"


def test_hemsire_acarsa_randevusuz_hasta_atanmaz(db):
    conn, users = db
    hasta = _patient(conn)
    assert apply_appointment(conn, hasta, _actor(users), TODAY) is None


def test_baska_doktordan_randevuda_devir(db):
    conn, users = db
    hasta = _patient(conn)
    apply_appointment(conn, hasta, _actor(users, "d1", "doktor"), TODAY)
    _store(conn, users, [("Deneme Örnekoğlu", "Demo İki", TODAY, None)])
    assert apply_appointment(conn, hasta, _actor(users), TODAY) == users["d2"]
    bitis = conn.execute("SELECT bitis FROM hasta_doktor WHERE doktor_id = %s", (users["d1"],)).fetchone()[0]
    assert bitis is not None
    log = conn.execute("SELECT ayrinti FROM islem_kaydi WHERE islem = 'doktor_atandi' ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert log["eski"] == users["d1"] and log["yeni"] == users["d2"]


def test_liste_sonradan_yuklenince_bekleyen_hasta_atanir(db):
    conn, users = db
    hasta = _patient(conn)
    _nurse_access(conn, users, hasta)
    assert current_doctor(conn, hasta) is None
    result = _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, None)])
    assert result["eslesen_hasta"] == 1
    assert current_doctor(conn, hasta) == users["d1"]


def test_dokunulmamis_arsiv_hastasi_atanmaz(db):
    conn, users = db
    arsiv = _patient(conn, archive=True)
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, None)])
    assert current_doctor(conn, arsiv) is None
    assert arsiv not in unassigned_patient_ids(conn, datetime.now(timezone.utc))


def test_taninmayan_doktor_sayilir(db):
    conn, users = db
    result = _store(conn, users, [("Deneme Örnekoğlu", "Dr. Yok Böyle", TODAY, None)])
    assert result["taninmayan_doktor"] == 1 and result["eklenen"] == 0
    assert conn.execute("SELECT count(*) FROM randevu").fetchone()[0] == 0


def test_iki_gunluk_temizlik(db):
    conn, users = db
    _store(conn, users, [("Eski Kayıt", "Demo Bir", None, None)], today=TODAY - timedelta(days=3))
    assert conn.execute("SELECT count(*) FROM randevu").fetchone()[0] == 1
    _store(conn, users, [("Yeni Kayıt", "Demo Bir", None, None)])
    assert [r[0] for r in conn.execute("SELECT ad_soyad_katli FROM randevu")] == [_fold_name("Yeni Kayıt")]


def test_tarihli_randevu_baska_hastaya_bagliyse_eslesmez(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, date(1980, 2, 1))])
    randevu_id = conn.execute("SELECT id FROM randevu").fetchone()[0]
    conn.execute("UPDATE randevu SET hasta_id = %s WHERE id = %s", (_patient(conn), randevu_id))
    impostor = _patient(conn)
    assert find_appointment(conn, impostor, TODAY) is None


def test_zehirlenmis_ayni_ad_sayimi_sessizce_atamaz(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, None)])
    original = _patient(conn)
    _patient(conn)  # Aynı adı taşıyan ek kayıt, adı tekilleştirmeyi belirsiz yapmalı.
    assert find_appointment(conn, original, TODAY) is None


def test_bugunku_baska_hastaya_bagli_randevu_dunkuye_dusmez(db):
    conn, users = db
    _store(conn, users, [
        ("Deneme Örnekoğlu", "Demo Bir", TODAY - timedelta(days=1), None),
        ("Deneme Örnekoğlu", "Demo İki", TODAY, None),
    ])
    today_id = conn.execute("SELECT id FROM randevu WHERE tarih = %s", (TODAY.isoformat(),)).fetchone()[0]
    conn.execute("UPDATE randevu SET hasta_id = %s WHERE id = %s", (_patient(conn), today_id))
    assert find_appointment(conn, _patient(conn), TODAY) is None


def test_cift_kayit_randevu_yukleme_ozetinde_elle_inceleme_ister(db):
    conn, users = db
    _patient(conn); _patient(conn)
    result = _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, date(1980, 2, 1))])
    assert result["elle_inceleme_gerekli"] == 1


def test_ayni_gun_yeniden_yukleme_eslesenleri_korur(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, None), ("Başka Kişi", "Demo Bir", TODAY, None)])
    hasta = _patient(conn)
    apply_appointment(conn, hasta, _actor(users), TODAY)
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, None), ("Üçüncü Kişi", "Demo İki", TODAY, None)])
    names = sorted(r[0] for r in conn.execute("SELECT ad_soyad_katli FROM randevu"))
    assert _fold_name("Başka Kişi") not in names and _fold_name("Üçüncü Kişi") in names
    assert conn.execute("SELECT count(*) FROM randevu WHERE hasta_id = %s", (hasta,)).fetchone()[0] == 1


def test_hemsireye_atama_reddedilir(db):
    conn, users = db
    with pytest.raises(RecordError) as exc:
        assign(conn, _patient(conn), users["n"], "admin_atadi", users["a"])
    assert exc.value.code == "doktor_gecersiz"


def test_can_view_patient(db):
    conn, users = db
    hasta = _patient(conn)
    assign(conn, hasta, users["d1"], "admin_atadi", users["a"])
    doctor1, doctor2 = {"id": users["d1"], "rol": "doktor"}, {"id": users["d2"], "rol": "doktor"}
    assert can_view_patient(conn, doctor1, hasta) and not can_view_patient(conn, doctor2, hasta)
    assert not can_view_patient(conn, {"id": users["n"], "rol": "hemsire"}, hasta)
    assign(conn, hasta, users["d2"], "degistirildi", users["d1"])
    assert not can_view_patient(conn, doctor1, hasta) and can_view_patient(conn, doctor2, hasta)


def test_ayni_adli_iki_hasta_tarihsiz_randevu_atanmaz(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, None)])
    first, second = _patient(conn), _patient(conn, birth="05.05.1960")
    assert apply_appointment(conn, first, _actor(users), TODAY) is None
    assert apply_appointment(conn, second, _actor(users), TODAY) is None


def test_ayni_adli_iki_hasta_tarihli_randevu_dogum_tarihiyle_ayirir(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, date(1980, 2, 1))])
    right, other = _patient(conn), _patient(conn, birth="05.05.1960")
    assert apply_appointment(conn, other, _actor(users), TODAY) is None
    assert apply_appointment(conn, right, _actor(users), TODAY) == users["d1"]


def test_baska_hastaya_baglanmis_randevu_ikinci_hastaya_atanmaz(db):
    conn, users = db
    _store(conn, users, [("Deneme Örnekoğlu", "Demo Bir", TODAY, date(1980, 2, 1))])
    first, duplicate = _patient(conn), _patient(conn)  # aynı ad ve doğum tarihi
    assert apply_appointment(conn, first, _actor(users), TODAY) is None
    assert apply_appointment(conn, duplicate, _actor(users), TODAY) is None


def test_yeniden_yuklemede_taninmayan_doktorlu_satir_eski_gunu_temizler(db):
    conn, users = db
    _store(conn, users, [("Eski Kayıt", "Demo Bir", TODAY, None)])
    _store(conn, users, [("Yeni Kayıt", "Dr. Yok Böyle", TODAY, None)])
    assert conn.execute("SELECT count(*) FROM randevu").fetchone()[0] == 0
