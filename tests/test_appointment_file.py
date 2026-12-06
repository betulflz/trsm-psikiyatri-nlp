import io
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook

from trsm.mobile_api.appointment_file import (
    AppointmentFileError, fold_doctor_name, parse_appointment_file, parse_date, template_csv, template_xlsx,
)
from trsm.mobile_api.patients import _fold_name

HEADER = "Randevu Tarihi;Hasta Adı Soyadı;Doğum Tarihi;Hekim"


def _csv(text, encoding="utf-8"):
    return text.encode(encoding)


def _xlsx(rows):
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_baslik_birinci_satirda_csv_noktali_virgul():
    data = _csv(f"{HEADER}\n24.11.2026 09:30;Deneme Örnekoğlu;01.02.1980;Uzm. Dr. Demo Doktor")
    result = parse_appointment_file(data, "randevu.csv")
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.ad_soyad_katli == _fold_name("Deneme Örnekoğlu")
    assert row.doktor_katli == _fold_name("Demo Doktor")
    assert row.tarih == date(2026, 11, 24)
    assert row.dogum_tarihi == date(1980, 2, 1)
    assert result.bulunan_sutunlar["doktor"] == "Hekim"


def test_baslik_besinci_satirda_xlsx():
    data = _xlsx([
        ["XYZ Hastanesi"], [None], ["Filtre: 24.11.2026"], [],
        ["Randevu Tarihi", "HASTA ADI SOYADI", "HEKİM"],
        ["24.11.2026", "Test Kişioğlu", "Dr. Demo Doktor"],
    ])
    result = parse_appointment_file(data, "randevu.xlsx")
    assert [r.ad_soyad_katli for r in result.rows] == [_fold_name("Test Kişioğlu")]


@pytest.mark.parametrize("ad_basligi", ["Adı", "Hasta Adı"])
def test_ad_soyad_ayri_sutunlar(ad_basligi):
    data = _csv(f"{ad_basligi};Soyadı;Hekim\nTest;Kişioğlu;Demo Doktor")
    result = parse_appointment_file(data, "r.csv")
    assert result.rows[0].ad_soyad_katli == _fold_name("Test Kişioğlu")


@pytest.mark.parametrize("raw", ["Prof. Dr. Demo Doktor", "Doç.Dr. Demo Doktor", "Dr. Öğr. Üyesi Demo Doktor", "UZM. DR. DEMO DOKTOR"])
def test_unvanli_doktor_adi(raw):
    assert fold_doctor_name(raw) == _fold_name("Demo Doktor")


def test_excel_tarih_hucresi_ve_seri_sayi():
    assert parse_date(datetime(2026, 11, 24, 10, 0)) == date(2026, 11, 24)
    assert parse_date(46350) == date(1899, 12, 30) + timedelta(days=46350)
    assert parse_date("2026-11-24 10:15:00") == date(2026, 11, 24)
    assert parse_date("24/11/2026") == date(2026, 11, 24)
    assert parse_date("03/04/2026") == date(2026, 4, 3)  # gün önce
    assert parse_date("32.13.2026") is None
    assert parse_date("yarın") is None


def test_cp1254_kodlamali_csv():
    data = _csv("Hasta Adı;Hekim\nİsmail Işık;Dr. Demo Doktor", "cp1254")
    result = parse_appointment_file(data, "r.csv")
    assert result.rows[0].ad_soyad_katli == _fold_name("İsmail Işık")


def test_tc_ve_telefon_sutunu_saklanmaz():
    data = _csv("TC Kimlik No;Hasta Adı Soyadı;Telefon;Hekim\n12345678901;Deneme Örnekoğlu;05550000000;Demo Doktor")
    result = parse_appointment_file(data, "r.csv")
    assert "12345678901" not in repr(result) and "05550000000" not in repr(result)
    assert set(result.bulunan_sutunlar) == {"ad_soyad", "doktor"}


def test_iptal_satiri_atlanir():
    data = _csv("Hasta Adı Soyadı;Hekim;Durum\nDeneme Örnekoğlu;Demo Doktor;İptal Edildi")
    result = parse_appointment_file(data, "r.csv")
    assert result.rows == [] and result.iptal == 1


def test_zorunlu_sutun_yoksa_baslik_bulunamadi():
    with pytest.raises(AppointmentFileError) as exc:
        parse_appointment_file(_csv("Hasta Adı;Tarih\nDeneme Örnekoğlu;24.11.2026"), "r.csv")
    assert exc.value.code == "baslik_bulunamadi"
    assert exc.value.adaylar == ["Hasta Adı", "Tarih"] and exc.value.eksik == ["doktor"]


def test_baslik_bulunamazsa_hucre_degeri_hata_nesnesine_girmez():
    # Başlıksız dosyada ilk satır veridir; hata nesnesi ham hücre değeri taşımamalı.
    with pytest.raises(AppointmentFileError) as exc:
        parse_appointment_file(_csv("Deneme Örnekoğlu;12345678901;Demo Doktor"), "r.csv")
    assert "Deneme" not in repr(exc.value.adaylar) and "12345678901" not in repr(exc.value.adaylar)


def test_bos_ve_hatali_tarih_sayilir():
    data = _csv(f"{HEADER}\n24.11.2026;;;Demo Doktor\n32.13.2026;Deneme Örnekoğlu;;Demo Doktor\n24.11.2026;Test Kişioğlu;yok;Demo Doktor")
    result = parse_appointment_file(data, "r.csv")
    assert result.bos_satir == 1 and result.hatali_tarih == 1
    assert len(result.rows) == 1 and result.rows[0].dogum_tarihi is None  # okunamayan doğum tarihi satırı düşürmez


def test_buyuk_dosya_reddedilir():
    with pytest.raises(AppointmentFileError) as exc:
        parse_appointment_file(b"x" * (5 * 1024 * 1024 + 1), "r.csv")
    assert exc.value.code == "dosya_buyuk"
    lines = "\n".join(f"24.11.2026;Kişi {i};;Demo Doktor" for i in range(5001))
    with pytest.raises(AppointmentFileError) as exc:
        parse_appointment_file(_csv(f"{HEADER}\n{lines}"), "r.csv")
    assert exc.value.code == "dosya_buyuk"


def test_bilinmeyen_uzanti_ve_bozuk_xlsx():
    for name, data in (("randevu.pdf", b"%PDF"), ("randevu.xlsx", b"zip degil")):
        with pytest.raises(AppointmentFileError) as exc:
            parse_appointment_file(data, name)
        assert exc.value.code == "dosya_gecersiz"


def test_sablon_kendi_okuyucusundan_gecer():
    assert len(parse_appointment_file(template_csv(), "s.csv").rows) == 3
    assert len(parse_appointment_file(template_xlsx(), "s.xlsx").rows) == 3


def test_zip_bombasi_xlsx_reddedilir():
    import zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/buyuk.xml", b"\0" * (60 * 1024 * 1024))
    assert len(buffer.getvalue()) < 5 * 1024 * 1024  # sıkıştırılmış boyut sınırı geçer
    with pytest.raises(AppointmentFileError) as exc:
        parse_appointment_file(buffer.getvalue(), "r.xlsx")
    assert exc.value.code == "dosya_buyuk"


def test_csv_asiri_buyuk_alan_dosya_gecersiz():
    with pytest.raises(AppointmentFileError) as exc:
        parse_appointment_file(_csv("Hasta Adı;Hekim\n" + "x" * 200_000 + ";Demo Doktor"), "r.csv")
    assert exc.value.code == "dosya_gecersiz"


def test_csv_ham_satir_siniri():
    with pytest.raises(AppointmentFileError) as exc:
        parse_appointment_file(_csv("a;b\n" * 20_001), "r.csv")
    assert exc.value.code == "dosya_buyuk"
