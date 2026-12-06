import pandas as pd

from trsm.page_continuation import CONTINUATION_THRESHOLD, build_continuation_rule
from trsm.page_types import pdf_key, resolve_page_types


def _df(pdfs):
    """{pdf: {sayfa: [(müdahale, sonuç), ...]}} -> Excel benzeri DataFrame."""
    records = [(name, page, m, s) for name, pages in pdfs.items()
               for page, rows in pages.items() for m, s in rows]
    return pd.DataFrame(records, columns=["Dosya", "Sayfa", "Müdahale", "Sonuç"])


def _table(n=8):
    return [("12.03.2024", f"Sertralin {50 + i} mg kontrol, uyku düzeni iyi") for i in range(n)]


def _note():
    return [("Rapor", None)]


def _training_corpus(count=120):
    """005 sayfaları tablo gibi devam ediyor; 005'ten sonra gelen tek satırlık sayfa başka tür."""
    pdfs, known = {}, {}
    for i in range(count):
        name = f"p{i}"
        pdfs[name] = {1: _table(), 2: _table(), 3: _note()}
        key = pdf_key(name)
        known[(key, 1)] = "RH.FR.005"
        known[(key, 2)] = "RH.FR.005"
        known[(key, 3)] = "RH.FR.001"
    return pdfs, known


def test_benzer_sayfa_devam_eder_farkli_sayfa_etmez():
    pdfs, known = _training_corpus()
    pdfs["yeni"] = {1: _table(), 2: _table(), 3: _note()}
    rule = build_continuation_rule(_df(pdfs), known)
    key = pdf_key("yeni")
    assert rule(key, 2) is True
    assert rule(key, 3) is False
    assert 0 < CONTINUATION_THRESHOLD < 1


def test_yetersiz_veride_tahmin_yok():
    pdfs, known = _training_corpus(count=2)
    rule = build_continuation_rule(_df(pdfs), known)
    assert rule(pdf_key("p0"), 2) is False


def test_cozumleme_continues_hayir_derse_belirsiz():
    a = pdf_key("a")
    header = {(a, 1): "RH.FR.005", (a, 2): None}
    assert resolve_page_types(header, {}, continues=lambda k, p: False)[(a, 2)] == (None, "belirsiz")
    assert resolve_page_types(header, {}, continues=lambda k, p: True)[(a, 2)] == (
        "RH.FR.005", "onceki_sayfa")


def test_kapi_verilmisse_belirsiz_sayfa_zinciri_koparir():
    # Kapı sayfa 3'ü yalnız sayfa 2 ile karşılaştırır; sayfa 2 türsüzse 005 onun üzerinden taşınmaz.
    a = pdf_key("a")
    header = {(a, 1): "RH.FR.005", (a, 2): None, (a, 3): None}
    result = resolve_page_types(header, {}, continues=lambda k, p: True)
    assert result[(a, 2)] == ("RH.FR.005", "onceki_sayfa")  # bitişik sayfa 1, kapı evet dedi
    header = {(a, 1): "RH.FR.005", (a, 2): None, (a, 3): None}
    result = resolve_page_types(header, {}, continues=lambda k, p: p == 3)
    assert result[(a, 2)] == (None, "belirsiz")
    assert result[(a, 3)] == (None, "belirsiz")  # türü bilinmeyen sayfa 2'nin ötesinden taşınmaz


def test_kapisiz_eski_davranis_ayni():
    a = pdf_key("a")
    header = {(a, 1): "RH.FR.005", (a, 2): None, (a, 3): None}
    assert resolve_page_types(header, {})[(a, 3)] == ("RH.FR.005", "onceki_sayfa")
