from trsm.form_parsing import (
    CARE_PLAN_HEADERS,
    HOME_VISIT_HEADERS,
    PRINTED_LABELS,
    PSYCHOEDUCATION_HEADERS,
    RISK_QUESTIONS,
    is_printed_label,
    normalize_label,
    parse_patient_info,
    parse_risk_rows,
    parse_weight_rows,
    split_sections,
)


def test_basili_etiket():
    assert is_printed_label("Yayın Tarihi")
    assert is_printed_label("RH.FR")
    assert is_printed_label("OKUNAMADI")
    assert is_printed_label(None)
    assert not is_printed_label("Sertralin 50 mg başlandı")


def test_turkce_buyuk_harf():
    assert normalize_label("değerlendirme") == "DEĞERLENDIRME"
    assert normalize_label("değerlendirme") in PRINTED_LABELS
    assert normalize_label("Yayın Tarihi 12.03") == "YAYIN TARIHI"


def test_bolumler_ve_kimlik_atilir():
    rows = [("HASTANIN ADI VE SOYADI", "Ayşe Örnek"), ("ZİYARETİN KAPSAMI", "ilaç kontrolü")]
    sections = split_sections(rows, HOME_VISIT_HEADERS)
    assert sections["kapsam"] == "ilaç kontrolü"
    assert "Ayşe" not in " ".join(sections.values())


def test_kimlik_ayni_hucrede_atilir():
    rows = [("Hastanın adı ve soyadı: Ayşe Örnek", None), ("Öneri", "kontrol")]
    sections = split_sections(rows, HOME_VISIT_HEADERS)
    assert sections == {"oneri": "kontrol"}


def test_deger_ayni_hucrede_kalir():
    sections = split_sections([("Tarih ve saat: 12.03.2023 14:00", None)], HOME_VISIT_HEADERS)
    assert sections["tarih"] == "12.03.2023 14:00"


def test_bakim_plani_basliksiz_metin():
    rows = [("kontrol notu", None), ("MEVCUT DURUM", "uykusuz"), ("AMAÇ/HEDEF", "uyku düzeni")]
    sections = split_sections(rows, CARE_PLAN_HEADERS)
    assert sections["ayristirilmamis"] == "kontrol notu"
    assert sections["mevcut_durum"] == "uykusuz"
    assert sections["amac_hedef"] == "uyku düzeni"


def test_psikoegitim_basliklari():
    rows = [("Eğitim konuları", "ilaç uyumu"), ("Değerlendirme", "katıldı")]
    sections = split_sections(rows, PSYCHOEDUCATION_HEADERS)
    assert sections == {"egitim_konulari": "ilaç uyumu", "degerlendirme": "katıldı"}


def test_risk_eslesme():
    rows = [
        ("Intihar düşüncesi var mı", "EVET"),
        ("Silahlara erişimi var mi", "Hayır"),
        ("anlamsız metin", "EVET"),
    ]
    assert parse_risk_rows(rows) == [("intihar_dusuncesi", "EVET"), ("silaha_erisim", "HAYIR")]


def test_risk_bos_cevap():
    assert parse_risk_rows([("İntihar düşüncesi var mı", "OKUNAMADI")]) == [
        ("intihar_dusuncesi", None)
    ]


def test_risk_ayni_soru_ilk_cevapli():
    rows = [
        ("İntihar düşüncesi var mı", None),
        ("İntihar düşüncesi var mı", "HAYIR"),
        ("İntihar düşüncesi var mı", "EVET"),
    ]
    assert parse_risk_rows(rows) == [("intihar_dusuncesi", "HAYIR")]


def test_risk_sorulari_gecerli():
    assert len(RISK_QUESTIONS) >= 25
    assert {bolum for bolum, _ in RISK_QUESTIONS.values()} == {
        "intihar", "baskalarina_zarar", "kendini_ihmal", "istismar",
    }


def test_kilo_aralik():
    rows = [("165", "72,5"), ("2023", "15")]
    assert parse_weight_rows(rows, ["01.02.2023", "02.02.2023"]) == [
        {"tarih": "01.02.2023", "boy_cm": 165.0, "kilo_kg": 72.5}
    ]


def test_hasta_bilgi_kimlik_yok():
    info = parse_patient_info(
        "TC Kimlik No : 12345678901 Cinsiyet: ☑ Kadın Meslek: öğretmen"
    )
    assert info["meslek"] == "öğretmen"
    assert info["cinsiyet"] == "Kadın"
    assert not any("12345678901" in str(v) for v in info.values())
    assert "tc" not in info
    assert set(info) == {
        "cinsiyet", "dogum_tarihi", "egitim", "medeni_durum", "meslek", "gelir",
        "barinma", "kimlerle_yasiyor", "oyku", "tani",
    }


def test_hasta_bilgi_dogum_tarihi_ve_alanlar():
    info = parse_patient_info(
        "Doğum Tarihi: 05.03.1980 Eğitim: lise Medeni Durum: evli Barınma: kendi evi Tanı: depresyon"
    )
    assert info["dogum_tarihi"] == "05.03.1980"
    assert info["egitim"] == "lise"
    assert info["medeni_durum"] == "evli"
    assert info["barinma"] == "kendi evi"
    assert info["tani"] == "depresyon"
    assert info["gelir"] is None


def test_kimlik_basliklari_her_formda_atilir():
    care = split_sections(
        [("ADI SOYADI", "Ayşe Örnek"), ("Telefon:", "0532 111 22 33"), ("MEVCUT DURUM", "uykusuz")],
        CARE_PLAN_HEADERS,
    )
    assert care == {"mevcut_durum": "uykusuz"}
    psych = split_sections(
        [("Hasta adı soyadı: Ayşe Örnek", None), ("TC Kimlik No:", "12345678901"),
         ("Eğitim konuları", "ilaç uyumu")],
        PSYCHOEDUCATION_HEADERS,
    )
    assert psych == {"egitim_konulari": "ilaç uyumu"}


def test_kimlik_basligi_yalniz_etiket_sinirinda():
    sections = split_sections([("MEVCUT DURUM", "Telefonla arandı, adresi sorulmadı")], CARE_PLAN_HEADERS)
    assert sections["mevcut_durum"] == "Telefonla arandı, adresi sorulmadı"
    sections = split_sections([("Telefonla arandı", None)], CARE_PLAN_HEADERS)
    assert sections == {"ayristirilmamis": "Telefonla arandı"}


def test_risk_belirsiz_eslesme_bos_kalir(monkeypatch):
    from trsm import form_parsing

    monkeypatch.setattr(form_parsing, "_NORMALIZED_RISK", {
        "a": normalize_label("SILAHLARA ERISIMI VAR MI"),
        "b": normalize_label("SILAHLARA ERISIMI VAR MU"),
    })
    assert parse_risk_rows([("Silahlara erişimi var mı", "EVET")]) == []


def test_kimlik_etiketleri_deidentify_kayit_defteriyle_atilir():
    rows = [("Baba adı", "Ali Veli"), ("Yakını", "Ayşe Örnek"), ("GSM", "0555 111 22 33"),
            ("Sicil No", "99887"), ("MEVCUT DURUM", "uykusuz")]
    assert split_sections(rows, CARE_PLAN_HEADERS) == {"mevcut_durum": "uykusuz"}


def test_kimlik_etiketi_niteleyicili():
    from trsm.form_parsing import is_identity_label

    for label in ("Hastanın yakını", "Ev adresi", "Cep telefonu", "HASTA YAKINI", "Hasta adı soyadı"):
        assert is_identity_label(label), label
    for label in ("Hasta ve eşi", "Hasta ve eşi ile görüşüldü, yakını", "Hasta kontrol"):
        assert not is_identity_label(label), label
