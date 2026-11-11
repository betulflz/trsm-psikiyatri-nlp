from tests.pg import fresh_connection
from trsm.db import create_schema
from trsm.legacy_copy import copy_non_excel_data


def _user(conn, name, password_hash="hash"):
    conn.execute(
        """INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, olusturma_zamani)
           VALUES (%s, %s, 'doktor', %s, '2026-11-10')""",
        (name, name.upper(), password_hash),
    )


def _pair():
    src, dst = fresh_connection(), fresh_connection()
    create_schema(src)
    create_schema(dst)
    return src, dst


def test_kullanici_tasinir():
    src, dst = _pair()
    _user(src, "a", "hash-a")
    _user(src, "b", "hash-b")
    src.commit()
    report = copy_non_excel_data(src, dst)
    assert report["kullanici"] == 2
    assert dst.execute("SELECT kullanici_adi, sifre_hash FROM kullanici ORDER BY 1").fetchall() == [
        ("a", "hash-a"), ("b", "hash-b"),
    ]


def test_anon_hasta_ve_iliskileri():
    src, dst = _pair()
    # Hedefte kimlikler çakışsın diye önce bir hasta var.
    dst.execute("INSERT INTO hasta (dosya_adi) VALUES ('onceden-var')")
    anon = src.execute(
        "INSERT INTO hasta (dosya_adi, cinsiyet, dogum_tarihi) VALUES ('ANON-ABC', 'Kadın', '01.07.1980') RETURNING id"
    ).fetchone()[0]
    src.execute("INSERT INTO hasta (dosya_adi) VALUES ('gercek-hasta')")
    visit = src.execute(
        "INSERT INTO ziyaret (hasta_id, tarih, ham_mudahale_metni) VALUES (%s, '2026-01-01', 'x') RETURNING id",
        (anon,),
    ).fetchone()[0]
    src.execute(
        "INSERT INTO ilac_kullanimi (ziyaret_id, ilac_adi_ham, eslesme_guveni) VALUES (%s, 'x', 1.0)",
        (visit,),
    )
    src.execute("INSERT INTO semptom_kaydi (ziyaret_id, ifade_ham) VALUES (%s, 'uykusuzluk')", (visit,))
    src.commit()

    report = copy_non_excel_data(src, dst)
    assert report["anon_hasta"] == 1
    assert (report["anon_ziyaret"], report["anon_ilac"], report["anon_semptom"]) == (1, 1, 1)
    names = {r[0] for r in dst.execute("SELECT dosya_adi FROM hasta").fetchall()}
    assert names == {"onceden-var", "ANON-ABC"}
    assert dst.execute(
        """SELECT h.dosya_adi, h.cinsiyet, h.dogum_tarihi, i.ilac_adi_ham, s.ifade_ham
           FROM hasta h JOIN ziyaret z ON z.hasta_id = h.id
           JOIN ilac_kullanimi i ON i.ziyaret_id = z.id
           JOIN semptom_kaydi s ON s.ziyaret_id = z.id"""
    ).fetchall() == [("ANON-ABC", "Kadın", "01.07.1980", "x", "uykusuzluk")]


def test_iki_kez_calisirsa_kullanici_cogalmaz():
    src, dst = _pair()
    _user(src, "a")
    _user(src, "b")
    src.commit()
    copy_non_excel_data(src, dst)
    copy_non_excel_data(src, dst)
    assert dst.execute("SELECT COUNT(*) FROM kullanici").fetchone()[0] == 2


def test_kaynakta_anon_yoksa_sifir():
    src, dst = _pair()
    src.execute("INSERT INTO hasta (dosya_adi) VALUES ('gercek')")
    src.commit()
    report = copy_non_excel_data(src, dst)
    assert report["anon_hasta"] == 0 and report["anon_ziyaret"] == 0
    assert dst.execute("SELECT COUNT(*) FROM hasta").fetchone()[0] == 0


# --- Mobil raporların yeniden kurulumda korunması (uydurma veri) ---
from datetime import date  # noqa: E402

from trsm.legacy_copy import copy_mobile_reports  # noqa: E402
from trsm.mobile_api.patients import create_patient  # noqa: E402
from trsm.mobile_api.report_record import save_report  # noqa: E402

BUGUN = date(2026, 11, 11)
SAYFA = "MEVCUT DURUM uykusuz\nAMAÇ/HEDEF uyku düzeni"


def _mobil_rapor(src, hasta_id, user_name="doktor", key="istek-0001-abcd"):
    user_id = src.execute("SELECT id FROM kullanici WHERE kullanici_adi = %s", (user_name,)).fetchone()[0]
    return save_report(src, {"istek_kimligi": key, "hasta_id": hasta_id, "form_kodu": "RH.FR.001",
                             "onerilen_form_kodu": "RH.FR.005", "sayfalar": [SAYFA], "kimlik_onayi": True,
                             "rapor_tarihi": "2026-11-01"}, user_id, BUGUN)


def test_mobil_rapor_yeni_veritabanina_tasinir():
    src, dst = _pair()
    _user(src, "doktor")
    src.commit()
    hasta = create_patient(src, {"ad_soyad": "Deniz Örnekoğlu", "dogum_tarihi": "1984-03-05", "cinsiyet": "Kadın"}, BUGUN)
    _mobil_rapor(src, hasta["id"])
    copy_non_excel_data(src, dst)
    report = copy_mobile_reports(src, dst)
    assert report == {"mobil_hasta": 1, "mobil_belge": 1, "mobil_belge_hastasiz": 0}
    row = dst.execute(
        """SELECT b.kaynak, b.istek_kimligi, b.form_kodu, b.onerilen_form_kodu, b.tur_belirleme, b.tarih,
                  k.kullanici_adi, h.ad_soyad
           FROM belge b JOIN kullanici k ON k.id = b.kaydeden_kullanici_id JOIN hasta h ON h.id = b.hasta_id"""
    ).fetchone()
    assert row == ("mobil", "istek-0001-abcd", "RH.FR.001", "RH.FR.005", "doktor_degistirdi", "2026-11-01",
                   "doktor", "Deniz Örnekoğlu")
    assert dst.execute("SELECT COUNT(*) FROM bakim_plani_satiri").fetchone()[0] >= 1
    # İkinci kez çalıştırmak çoğaltmaz.
    assert copy_mobile_reports(src, dst) == {"mobil_hasta": 0, "mobil_belge": 0, "mobil_belge_hastasiz": 0}
    assert dst.execute("SELECT COUNT(*) FROM belge").fetchone()[0] == 1


def test_arsiv_hastasina_bagli_rapor_eslesir_ya_da_sayilir():
    src, dst = _pair()
    _user(src, "doktor")
    arsiv = src.execute("INSERT INTO hasta (dosya_adi) VALUES ('Klasor A') RETURNING id").fetchone()[0]
    yok = src.execute("INSERT INTO hasta (dosya_adi) VALUES ('Klasor B') RETURNING id").fetchone()[0]
    src.commit()
    _mobil_rapor(src, arsiv, key="istek-arsiv-a")
    _mobil_rapor(src, yok, key="istek-arsiv-b")
    dst.execute("INSERT INTO hasta (dosya_adi) VALUES ('Klasor A')")
    dst.commit()
    copy_non_excel_data(src, dst)
    report = copy_mobile_reports(src, dst)
    assert report == {"mobil_hasta": 0, "mobil_belge": 1, "mobil_belge_hastasiz": 1}
    assert dst.execute(
        "SELECT h.dosya_adi FROM belge b JOIN hasta h ON h.id = b.hasta_id"
    ).fetchall() == [("Klasor A",)]


def test_eski_trsm_kaynaginda_bos_gecer():
    src, dst = fresh_connection(), fresh_connection()
    create_schema(dst)
    src.execute("CREATE TABLE hasta (id INTEGER PRIMARY KEY, dosya_adi TEXT)")  # belge tablosu yok
    src.commit()
    assert copy_mobile_reports(src, dst) == {"mobil_hasta": 0, "mobil_belge": 0, "mobil_belge_hastasiz": 0}
