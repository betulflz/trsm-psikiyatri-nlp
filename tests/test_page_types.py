import pandas as pd

from trsm.page_types import (
    VALID_CODES,
    excel_page_codes,
    load_header_codes,
    pdf_key,
    resolve_page_types,
)


def test_pdf_key_esitler():
    assert pdf_key("Ab  Cd.PDF") == pdf_key("ab cd")
    assert pdf_key("Ünal.pdf") == pdf_key("Ünal")  # NFD == NFC


def test_gecerli_kodlar():
    assert len(VALID_CODES) == 10
    assert "RH.FR.905" not in VALID_CODES


def test_gecersiz_kod_none(tmp_path):
    csv = tmp_path / "b.csv"
    csv.write_text(
        "kod,yol,sayfa\n"
        "RH.FR.905,/x/a.pdf,1\n"
        "SINIFLANAMADI,/x/a.pdf,2\n"
        "RH.FR.002,/x/a.pdf,3\n",
        encoding="utf-8",
    )
    codes = load_header_codes(csv)
    assert codes[(pdf_key("a.pdf"), 1)] is None
    assert codes[(pdf_key("a.pdf"), 2)] is None
    assert codes[(pdf_key("a.pdf"), 3)] == "RH.FR.002"


def test_excel_kodu_en_sik():
    df = pd.DataFrame({
        "Dosya": ["a", "a", "a", "a"],
        "Sayfa": [1, 1, 1, 2],
        "Müdahale": ["RH.FR.005", "RH FR 005", "RH.FR.002", "RH.FR.202"],
        "Sonuç": [None, None, "", None],
    })
    codes = excel_page_codes(df)
    assert codes[(pdf_key("a"), 1)] == "RH.FR.005"
    assert (pdf_key("a"), 2) not in codes


def test_cozumleme_sirasi():
    a = pdf_key("a")
    header = {(a, 1): "RH.FR.002", (a, 2): None, (a, 3): None}
    excel = {(a, 2): "RH.FR.004"}
    result = resolve_page_types(header, excel)
    assert result == {
        (a, 1): ("RH.FR.002", "vision_baslik"),
        (a, 2): ("RH.FR.004", "excel_kod"),
        (a, 3): ("RH.FR.004", "onceki_sayfa"),
    }


def test_ilk_sayfa_belirsiz():
    a = pdf_key("a")
    header = {(a, 1): None, (a, 2): "RH.FR.001"}
    result = resolve_page_types(header, {})
    assert result[(a, 1)] == (None, "belirsiz")
    assert result[(a, 2)] == ("RH.FR.001", "vision_baslik")


def test_basliklar_celisse_vision_kazanir():
    a = pdf_key("a")
    result = resolve_page_types({(a, 1): "RH.FR.001"}, {(a, 1): "RH.FR.005"})
    assert result[(a, 1)] == ("RH.FR.001", "vision_baslik")


def test_excelde_olup_basliktan_eksik_sayfa_yer_alir():
    a = pdf_key("a")
    result = resolve_page_types({(a, 1): "RH.FR.005"}, {(a, 3): "RH.FR.001"})
    assert result[(a, 3)] == ("RH.FR.001", "excel_kod")
    assert (a, 3) in result


def test_pdf_key_pdf_oncesi_bosluk():
    assert pdf_key("X .pdf") == pdf_key("x.pdf") == pdf_key("x")


def test_excel_kodu_bos_sayfa_cokertmez():
    df = pd.DataFrame({"Dosya": ["a", "a"], "Sayfa": [float("nan"), 2],
                       "Müdahale": ["RH.FR.005", "RH.FR.001"], "Sonuç": [None, None]})
    assert excel_page_codes(df) == {(pdf_key("a"), 2): "RH.FR.001"}
