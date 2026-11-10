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
    "RH.FR.006", "RH.FR.008", "RH.FR.009", "RH.FR.010", "F-TRSM-07",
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
