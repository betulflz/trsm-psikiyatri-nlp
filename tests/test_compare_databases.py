import csv

from tests.pg import fresh_connection, fresh_database_url
from trsm.db import create_schema, get_connection
from trsm.db_compare import compare_counts


def _belge(conn, hasta_id, kod):
    return conn.execute(
        "INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi) VALUES (%s, %s, 'x') RETURNING id",
        (hasta_id, kod),
    ).fetchone()[0]


def test_compare_counts():
    old, new = fresh_connection(), fresh_connection()
    create_schema(old)
    create_schema(new)
    old.execute("INSERT INTO hasta (dosya_adi) VALUES ('a')")
    hasta = new.execute("INSERT INTO hasta (dosya_adi) VALUES ('a') RETURNING id").fetchone()[0]
    _belge(new, hasta, "RH.FR.005")
    _belge(new, hasta, "RH.FR.004")
    rows = {name: (o, n) for name, o, n in compare_counts(old, new)}
    assert rows["hasta"] == (1, 1)
    assert rows["belge"] == (0, 2)
    assert rows["belge.form_kodu=RH.FR.005"] == (None, 1)


def test_compare_counts_eski_tabloda_yok():
    old, new = fresh_connection(), fresh_connection()
    create_schema(old)
    create_schema(new)
    old.execute("DROP TABLE belge, hasta_takip_notu, bakim_plani_satiri, hasta_bilgi, risk_cevabi, "
                "kilo_olcumu, ev_ziyareti, psikoegitim, ham_satir, belge_sayfa CASCADE")
    hasta = new.execute("INSERT INTO hasta (dosya_adi) VALUES ('a') RETURNING id").fetchone()[0]
    _belge(new, hasta, None)
    _belge(new, hasta, None)
    rows = {name: (o, n) for name, o, n in compare_counts(old, new)}
    assert rows["belge"] == (None, 2)
    assert rows["belge.form_kodu=belirsiz"] == (None, 2)


def test_sayfa_kontrol_listesi(tmp_path):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "export_page_type_check", Path(__file__).parent.parent / "scripts" / "export_page_type_check.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    url = fresh_database_url()
    with get_connection(url) as conn:
        create_schema(conn)
        hasta = conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('K') RETURNING id").fetchone()[0]
        conn.execute(
            "INSERT INTO hasta_dosya (hasta_id, dosya_adi, kaynak_klasor) VALUES (%s, 'a.pdf', 'K')", (hasta,)
        )
        for page, source in ((1, "vision_baslik"), (2, "onceki_sayfa"), (3, "onceki_sayfa")):
            belge = conn.execute(
                "INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi) VALUES (%s, 'RH.FR.005', 'a.pdf') RETURNING id",
                (hasta,),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, %s, %s)",
                (belge, page, source),
            )
        conn.commit()
    out = tmp_path / "kontrol.csv"
    written = module.export_page_type_check(url, out, n=30, seed=42)
    assert written == 2  # yalnız 'onceki_sayfa' sayfaları
    with open(out, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["sayfa_no"] for r in rows] == ["2", "3"]
    assert rows[0]["kaynak_klasor"] == "K" and rows[0]["dosya_adi"] == "a.pdf"
    assert rows[0]["atanan_tur"] == "RH.FR.005" and rows[0]["dogru_mu"] == ""


def test_sayfa_kontrol_listesi_formul_enjeksiyonu(tmp_path):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "export_page_type_check2", Path(__file__).parent.parent / "scripts" / "export_page_type_check.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    url = fresh_database_url()
    with get_connection(url) as conn:
        create_schema(conn)
        hasta = conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('K') RETURNING id").fetchone()[0]
        conn.execute(
            "INSERT INTO hasta_dosya (hasta_id, dosya_adi, kaynak_klasor) VALUES (%s, '=a.pdf', '=KLASOR')",
            (hasta,),
        )
        belge = conn.execute(
            "INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi) VALUES (%s, 'RH.FR.005', '=a.pdf') RETURNING id",
            (hasta,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, 2, 'onceki_sayfa')", (belge,)
        )
        conn.commit()
    out = tmp_path / "k.csv"
    module.export_page_type_check(url, out)
    with open(out, encoding="utf-8-sig", newline="") as handle:
        row = next(csv.DictReader(handle))
    assert not row["kaynak_klasor"].startswith("=") and not row["dosya_adi"].startswith("=")


def test_sayfa_kontrol_listesi_her_heuristik_kaynak_icin(tmp_path):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "export_page_type_check3", Path(__file__).parent.parent / "scripts" / "export_page_type_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    url = fresh_database_url()
    with get_connection(url) as conn:
        create_schema(conn)
        hasta = conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('K') RETURNING id").fetchone()[0]
        conn.execute("INSERT INTO hasta_dosya (hasta_id, dosya_adi, kaynak_klasor) VALUES (%s, 'a.pdf', 'K')", (hasta,))
        for page, source in ((1, "vision_baslik"), (2, "onceki_sayfa"), (3, "govde_kelime"), (4, "govde_kelime")):
            belge = conn.execute(
                "INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi) VALUES (%s, 'RH.FR.004', 'a.pdf') RETURNING id",
                (hasta,)).fetchone()[0]
            conn.execute("INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, %s, %s)", (belge, page, source))
        conn.commit()
    out = tmp_path / "k.csv"
    assert module.export_page_type_check(url, out, n=1, seed=1) == 2  # kaynak başına en fazla n
    with open(out, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert sorted(r["tur_kaynagi"] for r in rows) == ["govde_kelime", "onceki_sayfa"]
