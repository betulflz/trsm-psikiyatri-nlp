from collections import defaultdict

import pytest

from tests.pg import fresh_connection
from trsm.db import create_schema
from trsm.document_writer import write_document
from trsm.form_parsing import RISK_QUESTIONS


def _row(sol, sag, tarih=None):
    return {"sol": sol, "sag": sag, "sol_mask": sol, "sag_mask": sag, "tarih": tarih}


def _hazirla():
    conn = fresh_connection()
    create_schema(conn)
    cur = conn.cursor()
    cur.executemany(
        "INSERT INTO risk_sorusu (kod, bolum, metin) VALUES (%s, %s, %s) ON CONFLICT (kod) DO NOTHING",
        [(code, section, text) for code, (section, text) in RISK_QUESTIONS.items()],
    )
    question_ids = dict(cur.execute("SELECT kod, id FROM risk_sorusu").fetchall())
    hasta_id = cur.execute("INSERT INTO hasta (dosya_adi) VALUES ('H1') RETURNING id").fetchone()[0]
    return conn, cur, question_ids, hasta_id


def test_write_document_risk_ve_ham_satir():
    conn, cur, question_ids, hasta_id = _hazirla()
    report = defaultdict(int)
    rows = [_row("İntihar düşüncesi var mı", "HAYIR"), _row("Silahlara erişimi var mı", "EVET")]
    belge_id = write_document(
        cur, report, hasta_id=hasta_id, form_code="RH.FR.004", source_name="x.pdf",
        pages=[(1, "mobil_doktor", rows)], question_ids=question_ids,
    )
    assert conn.execute("SELECT form_kodu FROM belge WHERE id = %s", (belge_id,)).fetchone()[0] == "RH.FR.004"
    assert conn.execute("SELECT COUNT(*) FROM belge_sayfa").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM ham_satir").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM risk_cevabi").fetchone()[0] == 2
    assert report["risk_cevabi"] == 2


def test_write_document_005_ziyaret_belgeye_bagli():
    conn, cur, question_ids, hasta_id = _hazirla()
    report = defaultdict(int)
    rows = [_row("Görüşme yapıldı", "iyi", None), _row("İlaç verildi", "devam", None)]
    belge_id = write_document(
        cur, report, hasta_id=hasta_id, form_code="RH.FR.005", source_name="x.pdf",
        pages=[(1, "mobil_doktor", rows)], question_ids=question_ids,
    )
    assert conn.execute("SELECT COUNT(*) FROM ziyaret").fetchone()[0] == 2
    assert conn.execute(
        "SELECT COUNT(*) FROM ziyaret WHERE belge_id = %s", (belge_id,)
    ).fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM hasta_takip_notu").fetchone()[0] == 2


def test_write_document_diger_yalniz_ham_satir():
    conn, cur, question_ids, hasta_id = _hazirla()
    report = defaultdict(int)
    kullanici_id = cur.execute(
        "INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, olusturma_zamani) "
        "VALUES ('u1', 'x', 'doktor', 'x', 'x') RETURNING id"
    ).fetchone()[0]
    belge_id = write_document(
        cur, report, hasta_id=hasta_id, form_code="DIGER", source_name="x.pdf",
        pages=[(1, "mobil_doktor", [_row("a", "b")])], question_ids=question_ids,
        belge_fields={"kaynak": "mobil", "istek_kimligi": "abc", "kaydeden_kullanici_id": kullanici_id},
    )
    assert conn.execute("SELECT kaynak, istek_kimligi FROM belge WHERE id = %s", (belge_id,)).fetchone() == ("mobil", "abc")
    assert conn.execute("SELECT COUNT(*) FROM ham_satir").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM ziyaret").fetchone()[0] == 0


def test_belge_fields_bilinmeyen_sutun_reddedilir():
    conn, cur, question_ids, hasta_id = _hazirla()
    with pytest.raises(ValueError):
        write_document(
            cur, defaultdict(int), hasta_id=hasta_id, form_code="DIGER", source_name="x",
            pages=[(1, "mobil_doktor", [_row("a", "b")])], question_ids=question_ids,
            belge_fields={"hasta_id; DROP TABLE belge": 1},
        )


def test_istek_kimligi_kullanicisiz_yazilmaz():
    conn, cur, question_ids, hasta_id = _hazirla()
    with pytest.raises(ValueError):
        write_document(
            cur, defaultdict(int), hasta_id=hasta_id, form_code="RH.FR.004", source_name="x.pdf",
            pages=[(1, "mobil_doktor", [_row("a", "b")])], question_ids=question_ids,
            belge_fields={"istek_kimligi": "k1"},
        )
    assert conn.execute("SELECT COUNT(*) FROM belge").fetchone()[0] == 0
