from trsm.form_parsing import RISK_QUESTIONS
from trsm.ocr_rows import page_rows, suggest_form_code


def test_evet_hayir_sag_hucreye():
    rows = page_rows("İntihar düşüncesi var mı HAYIR", None, "2026-11-11")
    assert len(rows) == 1
    assert rows[0]["sol"] == "İntihar düşüncesi var mı"
    assert rows[0]["sag"] == "HAYIR"
    assert rows[0]["tarih"] is None


def test_isaretli_secenek_sag_hucreye_ve_bos_satirlar_atlanir():
    rows = page_rows("\n  \nSoru bir ☑\nSoru iki evet\n", "RH.FR.004", "2026-11-11")
    assert [(r["sol"], r["sag"]) for r in rows] == [("Soru bir", "☑"), ("Soru iki", "evet")]


def test_005_tarihle_ziyaret_bolunur():
    text = "12.03.2024 Sertralin 50 mg\nuyku iyi\n15.04.2024 doz 100 mg"
    rows = page_rows(text, "RH.FR.005", "2026-11-11")
    assert len(rows) == 2
    assert rows[0]["tarih"] == "2024-03-12"
    assert "Sertralin 50 mg" in rows[0]["sol"] and "uyku iyi" in rows[0]["sol"]
    assert rows[1]["tarih"] == "2024-04-15"
    assert "doz 100 mg" in rows[1]["sol"]


def test_005_tarihsiz_sayfa_tek_ziyaret_rapor_tarihi():
    rows = page_rows("bir\niki\nüç", "RH.FR.005", "2026-11-11")
    assert len(rows) == 1
    assert rows[0]["tarih"] == "2026-11-11"
    assert rows[0]["sol"] == "bir\niki\nüç"


def test_iki_haneli_yil_ve_gecersiz_tarih():
    rows = page_rows("12/03/24 not", "RH.FR.001", "2026-11-11")
    assert rows[0]["tarih"] == "2024-03-12"
    rows = page_rows("31.02.2024 not", "RH.FR.001", "2026-11-11")
    assert rows[0]["tarih"] == "2026-11-11"


def test_diger_turde_satir_basina_tarih_ya_da_none():
    rows = page_rows("12.03.2024 not\nbaşka", "RH.FR.006", "2026-11-11")
    assert [r["tarih"] for r in rows] == ["2024-03-12", None]


def test_tur_onerisi_koddan():
    assert suggest_form_code(["RH.FR.001 BAKIM PLANI ..."]) == {
        "form_kodu": "RH.FR.001", "kaynak": "ocr_kod"}
    assert suggest_form_code(["R H.FR-004"])["form_kodu"] == "RH.FR.004"
    assert suggest_form_code(["giriş", "RH.FR.002 form"])["form_kodu"] == "RH.FR.002"


def test_tur_onerisi_govdeden_ve_bulunamadi():
    qs = [RISK_QUESTIONS[k][1] for k in list(RISK_QUESTIONS)[:3]]
    text = "\n".join(f"{q} HAYIR" for q in qs)
    assert suggest_form_code([text]) == {"form_kodu": "RH.FR.004", "kaynak": "govde_kelime"}
    assert suggest_form_code(["Epikriz ..."]) == {"form_kodu": "DIGER", "kaynak": "bulunamadi"}
    assert suggest_form_code(["RH.FR.007"]) == {"form_kodu": "DIGER", "kaynak": "bulunamadi"}


def test_sondaki_noktalama_ve_buyuk_i():
    assert page_rows("Soru HAYIR.", None, "2026-11-11")[0]["sag"] == "HAYIR"
    r = page_rows("Soru: Evet,", None, "2026-11-11")[0]
    assert (r["sol"], r["sag"]) == ("Soru:", "Evet")
    for word in ("HAYİR", "Hayır", "hayir"):
        assert page_rows(f"Soru {word}", None, "2026-11-11")[0]["sag"] == word


def test_uzun_satir_hizli_ve_bolunmez():
    import time
    line = ("ab " * 6000) + " " * 2000
    start = time.perf_counter()
    rows = page_rows(line, None, "2026-11-11")
    assert time.perf_counter() - start < 0.5
    assert rows[0]["sag"] == ""


def test_tarih_araligi_ve_yil_hanesi():
    rd = "2026-11-11"
    for text in ("12.03.202 Lustral", "12.03.2030 x", "01.01.1969 x"):
        assert page_rows(text, "RH.FR.005", rd)[0]["tarih"] == rd
    assert page_rows("12.03.24 x", "RH.FR.005", rd)[0]["tarih"] == "2024-03-12"
