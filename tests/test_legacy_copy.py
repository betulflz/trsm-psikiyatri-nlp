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
