"""İki veritabanındaki kayıt sayılarını karşılaştırır (yalnızca toplu sayılar)."""
from .db import table_exists

SHARED_TABLES = ("hasta", "ziyaret", "ilac_kullanimi", "semptom_kaydi", "kullanici")
NEW_TABLES = (
    "belge", "belge_sayfa", "ham_satir", "hasta_takip_notu", "bakim_plani_satiri",
    "hasta_bilgi", "risk_cevabi", "kilo_olcumu", "ev_ziyareti", "psikoegitim",
)
# (ad öneki, tablo, sütun, boş değer adı)
DISTRIBUTIONS = (
    ("belge_sayfa.tur_kaynagi", "belge_sayfa", "tur_kaynagi", "yok"),
    ("belge.form_kodu", "belge", "form_kodu", "belirsiz"),
)


def _count(conn, table):
    if not table_exists(conn, table):
        return None
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def compare_counts(old_conn, new_conn):
    """[(ad, eski, yeni)] döner; tablo yoksa değer `None`."""
    rows = [(table, _count(old_conn, table), _count(new_conn, table))
            for table in (*SHARED_TABLES, *NEW_TABLES)]
    for prefix, table, column, empty_name in DISTRIBUTIONS:
        if not table_exists(new_conn, table):
            continue
        counts = new_conn.execute(
            f"SELECT COALESCE({column}, %s), COUNT(*) FROM {table} GROUP BY 1 ORDER BY 1",
            (empty_name,),
        ).fetchall()
        rows.extend((f"{prefix}={value}", None, count) for value, count in counts)
    return rows
