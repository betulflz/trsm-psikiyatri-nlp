import psycopg
import pytest

from tests.pg import fresh_connection
from trsm.db import create_schema, drop_schema, table_columns, table_exists

NEW_TABLES = (
    "form_turu", "belge", "belge_sayfa", "ham_satir", "hasta_takip_notu",
    "bakim_plani_satiri", "hasta_bilgi", "risk_sorusu", "risk_cevabi",
    "kilo_olcumu", "ev_ziyareti", "psikoegitim",
)
TYPE_TABLES = (
    "hasta_takip_notu", "bakim_plani_satiri", "hasta_bilgi", "risk_cevabi",
    "kilo_olcumu", "ev_ziyareti", "psikoegitim",
)
FORBIDDEN = {"ad", "soyad", "ad_soyad", "tc", "tc_kimlik", "telefon", "adres", "eposta"}
VALID_CODES = {
    "RH.FR.001", "RH.FR.002", "RH.FR.003", "RH.FR.004", "RH.FR.005",
    "RH.FR.006", "RH.FR.008", "RH.FR.009", "RH.FR.010", "F-TRSM-07", "DIGER",
}


def test_yeni_tablolar_olusur():
    with fresh_connection() as conn:
        create_schema(conn)
        for table in NEW_TABLES:
            assert table_exists(conn, table), table


def test_form_turu_tohumlanir():
    with fresh_connection() as conn:
        create_schema(conn)
        create_schema(conn)  # tekrar çalıştırmak tohumu çoğaltmaz
        codes = [r[0] for r in conn.execute("SELECT kod FROM form_turu").fetchall()]
    assert set(codes) == VALID_CODES
    assert len(codes) == len(VALID_CODES)


def test_kimlik_sutunu_yok():
    with fresh_connection() as conn:
        create_schema(conn)
        for table in TYPE_TABLES:
            assert not (table_columns(conn, table) & FORBIDDEN), table


def test_drop_schema_yeni_tablolari_siler():
    with fresh_connection() as conn:
        create_schema(conn)
        drop_schema(conn)
        assert not table_exists(conn, "belge")
        assert not table_exists(conn, "ham_satir")


def test_tur_kaynagi_kisiti():
    with fresh_connection() as conn:
        create_schema(conn)
        hasta_id = conn.execute(
            "INSERT INTO hasta (dosya_adi) VALUES ('x') RETURNING id"
        ).fetchone()[0]
        belge_id = conn.execute(
            "INSERT INTO belge (hasta_id, kaynak_dosya_adi) VALUES (%s, 'x') RETURNING id",
            (hasta_id,),
        ).fetchone()[0]
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, 1, 'baska')",
                (belge_id,),
            )


def test_govde_kelime_kaynagi_kabul_edilir():
    with fresh_connection() as conn:
        create_schema(conn)
        hasta_id = conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('x') RETURNING id").fetchone()[0]
        belge_id = conn.execute(
            "INSERT INTO belge (hasta_id, kaynak_dosya_adi) VALUES (%s, 'x') RETURNING id", (hasta_id,)
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, 1, 'govde_kelime')",
            (belge_id,),
        )


def _belge_ekle(conn):
    hasta_id = conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('x') RETURNING id").fetchone()[0]
    return conn.execute(
        "INSERT INTO belge (hasta_id, kaynak_dosya_adi) VALUES (%s, 'x') RETURNING id", (hasta_id,)
    ).fetchone()[0]


def test_mobil_sutunlari_var():
    with fresh_connection() as conn:
        create_schema(conn)
        assert {
            "kaynak", "kaydeden_kullanici_id", "kayit_zamani",
            "onerilen_form_kodu", "tur_belirleme", "istek_kimligi",
        } <= table_columns(conn, "belge")
        assert "ad_soyad" in table_columns(conn, "hasta")
        assert "belge_id" in table_columns(conn, "ziyaret")


def test_diger_form_turu_ve_mobil_tur_kaynagi():
    with fresh_connection() as conn:
        create_schema(conn)
        ad = conn.execute("SELECT ad FROM form_turu WHERE kod = 'DIGER'").fetchone()[0]
        assert ad == "Diğer belge"
        belge_id = _belge_ekle(conn)
        conn.execute(
            "INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, 1, 'mobil_doktor')",
            (belge_id,),
        )
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, 2, 'uydurma')",
                (belge_id,),
            )


def test_sema_iki_kez_uygulanabilir():
    with fresh_connection() as conn:
        create_schema(conn)
        create_schema(conn)
        belge_id = _belge_ekle(conn)
        assert conn.execute("SELECT kaynak FROM belge WHERE id = %s", (belge_id,)).fetchone()[0] == "excel"


def test_eski_belge_tablosu_yukseltilir():
    # Yeni sütunlar olmadan kurulmuş bir veritabanı yeniden kurulmadan yükselir.
    with fresh_connection() as conn:
        create_schema(conn)
        for col in ("kaynak", "kaydeden_kullanici_id", "kayit_zamani",
                    "onerilen_form_kodu", "tur_belirleme", "istek_kimligi"):
            conn.execute(f"ALTER TABLE belge DROP COLUMN {col}")
        conn.execute("ALTER TABLE ziyaret DROP COLUMN belge_id")
        conn.execute("ALTER TABLE hasta DROP COLUMN ad_soyad")
        belge_id = _belge_ekle(conn)
        create_schema(conn)
        assert conn.execute("SELECT kaynak FROM belge WHERE id = %s", (belge_id,)).fetchone()[0] == "excel"
        assert "ad_soyad" in table_columns(conn, "hasta")


def _mobil_belge(conn, kullanici_id, istek):
    hasta_id = conn.execute("INSERT INTO hasta (dosya_adi) VALUES (%s) RETURNING id", (f"h{istek}{kullanici_id}",)).fetchone()[0]
    conn.execute(
        "INSERT INTO belge (hasta_id, kaynak_dosya_adi, kaydeden_kullanici_id, istek_kimligi) VALUES (%s, 'x', %s, %s)",
        (hasta_id, kullanici_id, istek),
    )


def _iki_kullanici(conn):
    return [
        conn.execute(
            "INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, olusturma_zamani) "
            "VALUES (%s, 'x', 'doktor', 'x', 'x') RETURNING id", (ad,)
        ).fetchone()[0]
        for ad in ("u1", "u2")
    ]


def test_istek_kimligi_kullaniciya_gore_benzersiz():
    with fresh_connection() as conn:
        create_schema(conn)
        a, b = _iki_kullanici(conn)
        _mobil_belge(conn, a, "k1")
        _mobil_belge(conn, b, "k1")  # başka kullanıcı: serbest
        with pytest.raises(psycopg.errors.UniqueViolation):
            _mobil_belge(conn, a, "k1")


def test_form_kodu_form_turune_bagli():
    with fresh_connection() as conn:
        create_schema(conn)
        hasta_id = conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('x') RETURNING id").fetchone()[0]
        for sutun, deger in (("form_kodu", "RH.FR.999"), ("onerilen_form_kodu", "X")):
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                with conn.transaction():
                    conn.execute(
                        f"INSERT INTO belge (hasta_id, kaynak_dosya_adi, {sutun}) VALUES (%s, 'x', %s)",
                        (hasta_id, deger),
                    )
        conn.execute("INSERT INTO belge (hasta_id, kaynak_dosya_adi, form_kodu, onerilen_form_kodu) VALUES (%s, 'x', 'DIGER', 'RH.FR.001')", (hasta_id,))


def test_eski_tekli_unique_bilesige_yukseltilir():
    with fresh_connection() as conn:
        create_schema(conn)
        conn.execute("ALTER TABLE belge ADD CONSTRAINT eski_tekli UNIQUE (istek_kimligi)")
        create_schema(conn)
        create_schema(conn)
        sayi = conn.execute(
            "SELECT count(*) FROM pg_constraint WHERE conrelid = 'belge'::regclass AND contype = 'u'"
        ).fetchone()[0]
        assert sayi == 1
        a, b = _iki_kullanici(conn)
        _mobil_belge(conn, a, "k1")
        _mobil_belge(conn, b, "k1")


def _belge_ham(conn, **alanlar):
    hasta_id = conn.execute("INSERT INTO hasta (dosya_adi) VALUES (%s) RETURNING id", (f"h{len(alanlar)}{id(alanlar)}",)).fetchone()[0]
    sutunlar = ["hasta_id", "kaynak_dosya_adi", *alanlar]
    conn.execute(
        f"INSERT INTO belge ({', '.join(sutunlar)}) VALUES ({', '.join(['%s'] * len(sutunlar))})",
        [hasta_id, "x", *alanlar.values()],
    )


def test_kullanicisiz_istek_kimligi_reddedilir():
    with fresh_connection() as conn:
        create_schema(conn)
        with pytest.raises(psycopg.errors.CheckViolation):
            _belge_ham(conn, istek_kimligi="k1")


def test_mobil_belge_kullanici_ve_anahtar_ister():
    with fresh_connection() as conn:
        create_schema(conn)
        kullanici, _ = _iki_kullanici(conn)
        for alanlar in (
            {"kaynak": "mobil"},
            {"kaynak": "mobil", "kaydeden_kullanici_id": kullanici},
            {"kaynak": "mobil", "istek_kimligi": "k1"},
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                with conn.transaction():
                    _belge_ham(conn, **alanlar)
        _belge_ham(conn, kaynak="mobil", kaydeden_kullanici_id=kullanici, istek_kimligi="k1")


def test_excel_satiri_kullanicisiz_birden_fazla_eklenir():
    with fresh_connection() as conn:
        create_schema(conn)
        create_schema(conn)
        _belge_ham(conn)
        _belge_ham(conn, tarih="2024-01-01")
        assert conn.execute("SELECT COUNT(*) FROM belge").fetchone()[0] == 2
