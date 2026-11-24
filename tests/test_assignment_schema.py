import psycopg
import pytest

from tests.pg import fresh_connection
from trsm.db import create_schema, table_columns, table_exists

NOW = "2026-11-24T10:00:00+00:00"


def _doctor(conn, name="doktor1"):
    return conn.execute(
        """INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, olusturma_zamani)
           VALUES (%s, %s, 'doktor', 'x', %s) RETURNING id""",
        (name, f"Dr {name}", NOW),
    ).fetchone()[0]


def _patient(conn, name="Deneme Örnekoğlu"):
    return conn.execute("INSERT INTO hasta (dosya_adi) VALUES (%s) RETURNING id", (name,)).fetchone()[0]


def test_yeni_tablolar_ve_sutunlar_var():
    with fresh_connection() as conn:
        create_schema(conn)
        for table in ("randevu", "hasta_doktor", "hemsire_erisim", "bekleyen_rapor", "islem_kaydi"):
            assert table_exists(conn, table), table
        assert {"randevu_adi", "oturum_surumu"} <= table_columns(conn, "kullanici")
        assert "gonderen_kullanici_id" in table_columns(conn, "belge")


def test_hastanin_tek_gecerli_doktoru_olur():
    with fresh_connection() as conn:
        create_schema(conn)
        d1, d2, hasta = _doctor(conn, "d1"), _doctor(conn, "d2"), _patient(conn)
        conn.commit()
        insert = """INSERT INTO hasta_doktor (hasta_id, doktor_id, baslangic, bitis, atama_sekli)
                    VALUES (%s, %s, %s, %s, 'randevu')"""
        conn.execute(insert, (hasta, d1, NOW, None))
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(insert, (hasta, d2, NOW, None))
        conn.rollback()
        conn.execute(insert, (hasta, d1, NOW, None))
        conn.execute("UPDATE hasta_doktor SET bitis = %s WHERE hasta_id = %s", (NOW, hasta))
        conn.execute(insert, (hasta, d2, NOW, None))  # bitişi dolu satır yeni satırı engellemez


@pytest.mark.parametrize("sql", [
    """INSERT INTO hasta_doktor (hasta_id, doktor_id, baslangic, atama_sekli) VALUES ({h}, {d}, 'x', 'uydurma')""",
    """INSERT INTO bekleyen_rapor (hasta_id, gonderen_kullanici_id, istek_kimligi, rapor_tarihi, sayfalar, durum, gonderme_zamani)
       VALUES ({h}, {d}, 'istek-0001', '2026-11-24', '[]', 'uydurma', 'x')""",
    """INSERT INTO hemsire_erisim (hemsire_id, hasta_id, baslangic, bitis, neden) VALUES ({d}, {h}, 'x', 'y', 'uydurma')""",
])
def test_atama_sekli_ve_durum_kisitlari(sql):
    with fresh_connection() as conn:
        create_schema(conn)
        doctor, hasta = _doctor(conn), _patient(conn)
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(sql.format(h=hasta, d=doctor))


def test_ayni_gonderen_ayni_istek_tek_bekleyen():
    with fresh_connection() as conn:
        create_schema(conn)
        doctor, hasta = _doctor(conn), _patient(conn)
        insert = """INSERT INTO bekleyen_rapor (hasta_id, gonderen_kullanici_id, istek_kimligi, rapor_tarihi, sayfalar, gonderme_zamani)
                    VALUES (%s, %s, 'istek-0001', '2026-11-24', '[]', %s)"""
        conn.execute(insert, (hasta, doctor, NOW))
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(insert, (hasta, doctor, NOW))


def test_sema_iki_kez_uygulanabilir():
    with fresh_connection() as conn:
        create_schema(conn)
        doctor = _doctor(conn)
        conn.commit()
        create_schema(conn)
        assert conn.execute("SELECT oturum_surumu FROM kullanici WHERE id = %s", (doctor,)).fetchone()[0] == 0


def test_drop_schema_atama_tablolarini_da_siler_ve_yeniden_kurar():
    from trsm.db import drop_schema
    with fresh_connection() as conn:
        create_schema(conn)
        drop_schema(conn)
        for table in ("randevu", "hasta_doktor", "hemsire_erisim", "bekleyen_rapor", "islem_kaydi"):
            assert not table_exists(conn, table), table
        create_schema(conn)
        fk_tables = {row[0] for row in conn.execute(
            """SELECT conrelid::regclass::text FROM pg_constraint
               WHERE contype = 'f' AND conrelid::regclass::text IN ('hasta_doktor', 'hemsire_erisim', 'bekleyen_rapor')"""
        )}
        assert fk_tables == {"hasta_doktor", "hemsire_erisim", "bekleyen_rapor"}


@pytest.mark.parametrize("table", ["hasta_doktor", "hemsire_erisim", "bekleyen_rapor", "islem_kaydi"])
def test_drop_schema_dolu_atama_ve_iz_tablolarini_silmez(table):
    from trsm.db import ProtectedDataError, drop_schema
    inserts = {
        "hasta_doktor": "INSERT INTO hasta_doktor (hasta_id, doktor_id, baslangic, atama_sekli) VALUES ({h}, {d}, 'x', 'randevu')",
        "hemsire_erisim": "INSERT INTO hemsire_erisim (hemsire_id, hasta_id, baslangic, bitis, neden) VALUES ({d}, {h}, 'x', 'y', 'hasta_acti')",
        "bekleyen_rapor": """INSERT INTO bekleyen_rapor (hasta_id, gonderen_kullanici_id, istek_kimligi, rapor_tarihi, sayfalar, gonderme_zamani)
                             VALUES ({h}, {d}, 'istek-0001', '2026-11-24', '[]', 'x')""",
        "islem_kaydi": "INSERT INTO islem_kaydi (kullanici_id, islem, hasta_id, zaman) VALUES ({d}, 'cikis', {h}, 'x')",
    }
    with fresh_connection() as conn:
        create_schema(conn)
        doctor, hasta = _doctor(conn), _patient(conn)
        conn.execute(inserts[table].format(h=hasta, d=doctor))
        conn.commit()
        with pytest.raises(ProtectedDataError, match=table):
            drop_schema(conn)
        assert table_exists(conn, table) and table_exists(conn, "hasta")  # hiçbir şey silinmedi
