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


from trsm.page_types import CARRY_TYPES, body_page_codes  # noqa: E402


def _body(rows_by_page):
    """{sayfa: [(müdahale, sonuç), ...]} -> body_page_codes sonucu (PDF 'a')."""
    records = [("a", page, m, s) for page, rows in rows_by_page.items() for m, s in rows]
    df = pd.DataFrame(records, columns=["Dosya", "Sayfa", "Müdahale", "Sonuç"])
    return body_page_codes(df)


def test_carry_yalniz_devam_eden_turler():
    assert CARRY_TYPES == frozenset({"RH.FR.005", "RH.FR.004"})
    a = pdf_key("a")
    for code, carried in (("RH.FR.005", True), ("RH.FR.004", True), ("RH.FR.002", False),
                          ("RH.FR.003", False), ("RH.FR.006", False), ("RH.FR.001", False)):
        result = resolve_page_types({(a, 1): code, (a, 2): None}, {})
        assert result[(a, 2)] == ((code, "onceki_sayfa") if carried else (None, "belirsiz")), code


def test_govde_kelime_siralamasi():
    a = pdf_key("a")
    body = {(a, 2): "RH.FR.003"}
    assert resolve_page_types({(a, 1): "RH.FR.005", (a, 2): None}, {}, body)[(a, 2)] == (
        "RH.FR.003", "govde_kelime")
    # Excel kodu gövdeden güçlüdür; başlık hepsinden güçlüdür.
    assert resolve_page_types({(a, 2): None}, {(a, 2): "RH.FR.001"}, body)[(a, 2)] == (
        "RH.FR.001", "excel_kod")
    assert resolve_page_types({(a, 2): "RH.FR.006"}, {(a, 2): "RH.FR.001"}, body)[(a, 2)] == (
        "RH.FR.006", "vision_baslik")


def test_govde_risk_sorulari():
    rows = [("İntihar düşüncesi var mı", "HAYIR"), ("Silahlara erişimi var mı", "HAYIR"),
            ("Kendine zarar verme planı ya da niyeti var mı", "HAYIR")]
    assert _body({2: rows}) == {(pdf_key("a"), 2): "RH.FR.004"}
    assert _body({2: rows[:2]}) == {}  # iki soru yetmez: en az üç farklı soru


def test_govde_hasta_bilgi_etiketleri():
    body = _body({1: [("Meslek: öğretmen", None), ("Medeni durum: evli", None), ("Eğitim: lise", None)]})
    assert body == {(pdf_key("a"), 1): "RH.FR.002"}


def test_govde_003_verilmez_ilac_dozu_boy_kilo_sanilmaz():
    # Gerçek veride gövdeyle 003 verilen 381 sayfanın yalnızca 6'sı 003'tü; sayılar çoğunlukla
    # mg dozuydu (1928 mg, 24 kg). Boy/kilo tablosu gövdeden güvenilir ayırt edilemez -> belirsiz.
    assert _body({3: [("Lustral 150 mg", "100 mg ye indirildi"), ("Risperdal 120 mg", "50 mg")]}) == {}
    assert _body({3: [("165", "72,5"), ("166", "73")]}) == {}


def test_govde_ev_ziyareti_bakim_plani_psikoegitim():
    body = _body({
        1: [("ZİYARETİN KAPSAMI", "ilaç kontrolü"), ("ÖNERİ", "kontrol")],
        2: [("MEVCUT DURUM", "uykusuz"), ("AMAÇ/HEDEF", "uyku düzeni")],
        3: [("EĞİTİM KONULARI", "ilaç uyumu"), ("DEĞERLENDİRME", "katıldı")],
    })
    a = pdf_key("a")
    assert body == {(a, 1): "RH.FR.006", (a, 2): "RH.FR.001", (a, 3): "RH.FR.010"}


def test_govde_belirsiz_ve_cakisan_sayfa_karar_vermez():
    # Takip notu: ilaç dozundaki sayılar kilo/boy sanılmamalı.
    assert _body({1: [("Sertralin 50 mg başlandı", "devam"), ("Olanzapin 120 mg", "iyi")]}) == {}
    # İki türün imzası birden varsa tahmin yok.
    both = _body({1: [("İntihar düşüncesi var mı", "HAYIR"), ("Silahlara erişimi var mı", "HAYIR"),
                      ("Kendine zarar verme planı ya da niyeti var mı", "HAYIR"), ("MEVCUT DURUM", "x"), ("AMAÇ/HEDEF", "y")]})
    assert both == {}


def test_govde_yalniz_istenen_sayfalar():
    df = pd.DataFrame({"Dosya": ["a", "a"], "Sayfa": [1, 2],
                       "Müdahale": ["Meslek: x", "Meslek: x"], "Sonuç": [None, None]})
    assert body_page_codes(df, only={(pdf_key("a"), 2)}) == {}


def test_govde_tansiyon_kilo_sayilmaz():
    assert _body({1: [("TA 120/80", "nabız 72"), ("TA 130/85", "iyi")]}) == {}
    assert _body({1: [("TA: 120 / 80 mmHg", None), ("TA: 130/85", None)]}) == {}


def test_govde_hasta_bilgi_yalniz_etiketli_alanlar_sayilir():
    # Cinsiyet ve doğum tarihi tek başına imza değildir; en az 3 etiketli alan gerekir.
    rows = [("Doğum Tarihi: 05.03.1980", "☑ Kadın"), ("Meslek: öğretmen", None)]
    assert _body({1: rows}) == {}


def test_govde_baslik_kelime_siniri():
    rows = [("ZİYARETİN KAPSAMINI sorguladık", None), ("ÖNERİ yok", None)]
    assert _body({1: rows}) == {}
