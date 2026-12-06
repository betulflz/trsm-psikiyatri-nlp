import openpyxl
import pandas as pd
import pytest

from tests.pg import fresh_connection, fresh_database_url
from trsm.db import create_schema, get_connection
from trsm.pipeline import DatabaseNotEmptyError
from trsm.typed_pipeline import run_typed_pipeline


class FakeModel:
    def encode(self, phrases):
        return [[float(len(p)), 0.0] for p in phrases]


@pytest.fixture
def inputs(tmp_path):
    rows = [
        ("test.pdf", 1, "Doğum Tarihi: 05.03.1980", "☑ Kadın", None),
        ("test.pdf", 2, "Stilizan 5mg tb -> 3x1. Uyku iyi.", "Devam", "09.08.2024"),
        ("test.pdf", 2, "Devam eden görüşme notu burada.", "Kontrol", None),
    ]
    df = pd.DataFrame(rows, columns=["Dosya", "Sayfa", "Müdahale", "Sonuç", "Tarih"])
    excel = tmp_path / "sample.xlsx"
    df.to_excel(excel, index=False)

    header = tmp_path / "basliklar.csv"
    header.write_text(
        "kod,yol,sayfa\n"
        "RH.FR.002,/arsiv/Kisi1/test.pdf,1\n"
        "RH.FR.005,/arsiv/Kisi1/test.pdf,2\n",
        encoding="utf-8",
    )
    root = tmp_path / "arsiv"
    (root / "Kisi1").mkdir(parents=True)
    (root / "Kisi1" / "test.pdf").write_bytes(b"")
    return {"excel": str(excel), "header": str(header), "roots": [str(root)]}


def run(inputs, url, **kwargs):
    return run_typed_pipeline(
        inputs["excel"], inputs["header"], inputs["roots"], url,
        symptom_model=FakeModel(), **kwargs,
    )


def _user(conn, name):
    conn.execute(
        """INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, olusturma_zamani)
           VALUES (%s, %s, 'doktor', 'h', '2026-11-10')""",
        (name, name),
    )


def test_uctan_uca(inputs):
    url = fresh_database_url()
    report = run(inputs, url)
    conn = get_connection(url)
    names = {r[0] for r in conn.execute("SELECT ilac_adi_normalize FROM ilac_kullanimi").fetchall()}
    assert "Stilizan" in names
    assert report["ziyaret"] >= 1
    assert report["excel_satiri"] == report["ham_satir"] == 3
    assert report["ilac_kullanimi"] == conn.execute("SELECT COUNT(*) FROM ilac_kullanimi").fetchone()[0]
    assert conn.execute("SELECT dogum_tarihi FROM hasta").fetchone() == ("05.03.1980",)


def test_dolu_veritabani_reddedilir(inputs):
    url = fresh_database_url()
    legacy_url = fresh_database_url()
    with get_connection(legacy_url) as legacy:
        create_schema(legacy)
        legacy.execute("INSERT INTO hasta (dosya_adi) VALUES ('eski-hasta')")
        _user(legacy, "doktor")
        legacy.commit()

    def legacy_counts():
        with get_connection(legacy_url) as legacy:
            return (
                legacy.execute("SELECT COUNT(*) FROM hasta").fetchone()[0],
                legacy.execute("SELECT COUNT(*) FROM kullanici").fetchone()[0],
            )

    before = legacy_counts()
    first = run(inputs, url, legacy_database_url=legacy_url)
    with pytest.raises(DatabaseNotEmptyError):
        run(inputs, url, legacy_database_url=legacy_url)
    second = run(inputs, url, legacy_database_url=legacy_url, overwrite=True)
    assert second["ham_satir"] == first["ham_satir"]
    assert legacy_counts() == before == (1, 1)


def test_legacy_url_verilirse_kullanici_gelir(inputs):
    url = fresh_database_url()
    legacy_url = fresh_database_url()
    with get_connection(legacy_url) as legacy:
        create_schema(legacy)
        _user(legacy, "doktor")
        legacy.commit()
    report = run(inputs, url, legacy_database_url=legacy_url)
    assert report["kullanici"] == 1
    assert get_connection(url).execute("SELECT COUNT(*) FROM kullanici").fetchone()[0] == 1


def test_ayni_veritabani_reddedilir(inputs):
    url = fresh_database_url()
    with pytest.raises(ValueError):
        run(inputs, url, legacy_database_url=url, overwrite=True)


def test_manuel_demografi_oncelikli(inputs, tmp_path):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["dosya_adi", "dogum_tarihi", "cinsiyet"])
    sheet.append(["test.pdf", "01.01.1970", "Erkek"])
    manual = tmp_path / "manuel.xlsx"
    workbook.save(manual)
    url = fresh_database_url()
    report = run(inputs, url, manual_demographics_path=str(manual))
    conn = get_connection(url)
    assert conn.execute(
        "SELECT dogum_tarihi, dogum_tarihi_kaynagi, cinsiyet, cinsiyet_kaynagi FROM hasta"
    ).fetchone() == ("01.01.1970", "manual_review", "Erkek", "manual_review")
    assert report["manuel_demografi_eslesen_hasta"] == 1


def test_yalniz_kullanici_olan_hedef_reddedilir(inputs):
    url = fresh_database_url()
    with get_connection(url) as conn:
        create_schema(conn)
        _user(conn, "doktor")
        conn.commit()
    with pytest.raises(DatabaseNotEmptyError) as error:
        run(inputs, url)
    assert "kullanici" in str(error.value)
    # Reddedilen çalıştırma hiçbir şeyi silmemiş olmalı.
    assert get_connection(url).execute("SELECT COUNT(*) FROM kullanici").fetchone()[0] == 1


def test_ayni_veritabani_farkli_yazimla_reddedilir(inputs):
    url = fresh_database_url()
    with get_connection(url) as conn:
        create_schema(conn)
        conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('korunmali')")
        conn.commit()
    same_database = f"{url}&application_name=baska-yazim"
    with pytest.raises(ValueError):
        run(inputs, url, legacy_database_url=same_database, overwrite=True)
    assert get_connection(url).execute("SELECT COUNT(*) FROM hasta").fetchone()[0] == 1


@pytest.mark.parametrize("url", ["", None])
def test_acik_hedef_adresi_gerekir(inputs, url):
    with pytest.raises(ValueError):
        run(inputs, url)


def _legacy_with_anon(legacy_url):
    with get_connection(legacy_url) as legacy:
        create_schema(legacy)
        anon = legacy.execute(
            "INSERT INTO hasta (dosya_adi) VALUES ('ANON-XYZ') RETURNING id"
        ).fetchone()[0]
        visit = legacy.execute(
            "INSERT INTO ziyaret (hasta_id, ham_mudahale_metni) VALUES (%s, 'Stilizan 5mg tb -> 3x1') RETURNING id",
            (anon,),
        ).fetchone()[0]
        legacy.execute(
            "INSERT INTO ilac_kullanimi (ziyaret_id, ilac_adi_normalize, ilac_adi_ham, eslesme_guveni) "
            "VALUES (%s, 'Stilizan', 'Stilizan', 1.0)", (visit,))
        legacy.execute("INSERT INTO semptom_kaydi (ziyaret_id, ifade_ham) VALUES (%s, 'uykusuzluk')", (visit,))
        legacy.commit()


def test_anon_ilac_ve_semptom_ciftlenmez(inputs):
    url, legacy_url = fresh_database_url(), fresh_database_url()
    _legacy_with_anon(legacy_url)
    run(inputs, url, legacy_database_url=legacy_url)
    conn = get_connection(url)
    assert conn.execute(
        """SELECT COUNT(*) FROM ilac_kullanimi i JOIN ziyaret z ON z.id = i.ziyaret_id
           JOIN hasta h ON h.id = z.hasta_id WHERE h.dosya_adi = 'ANON-XYZ'"""
    ).fetchone()[0] == 1
    assert conn.execute(
        """SELECT COUNT(*) FROM semptom_kaydi s JOIN ziyaret z ON z.id = s.ziyaret_id
           JOIN hasta h ON h.id = z.hasta_id WHERE h.dosya_adi = 'ANON-XYZ'"""
    ).fetchone()[0] == 1


def test_overwrite_girdi_hatasinda_hedefi_silmez(inputs, tmp_path):
    from pathlib import Path

    url = fresh_database_url()
    run(inputs, url)
    before = get_connection(url).execute("SELECT COUNT(*) FROM hasta").fetchone()[0]
    root = Path(inputs["roots"][0])
    (root / "Kisi2").mkdir()
    (root / "Kisi2" / "test.pdf").write_bytes(b"")  # aynı PDF adı iki klasörde
    with pytest.raises(ValueError) as error:
        run(inputs, url, overwrite=True)
    assert "Kisi1" not in str(error.value) and "test.pdf" not in str(error.value)
    assert error.value.__cause__ is None and error.value.__suppress_context__
    assert get_connection(url).execute("SELECT COUNT(*) FROM hasta").fetchone()[0] == before


def test_legacy_yoksa_kullanicili_hedef_overwrite_edilmez(inputs):
    url = fresh_database_url()
    with get_connection(url) as conn:
        create_schema(conn)
        _user(conn, "doktor")
        conn.commit()
    with pytest.raises(ValueError):
        run(inputs, url, overwrite=True)
    assert get_connection(url).execute("SELECT COUNT(*) FROM kullanici").fetchone()[0] == 1


def test_ayni_sema_farkli_search_path_reddedilir(inputs):
    import re

    url = fresh_database_url()
    with get_connection(url) as conn:
        create_schema(conn)
        conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('korunmali')")
        conn.commit()
    schema = re.search(r"pytest_[0-9a-f]+", url).group(0)
    extended = url.replace(schema, schema + "%2Cpublic")
    assert extended != url
    with pytest.raises(ValueError):
        run(inputs, url, legacy_database_url=extended, overwrite=True)
    assert get_connection(url).execute("SELECT COUNT(*) FROM hasta").fetchone()[0] == 1


def test_legacy_yoksa_mobil_kayitli_hedef_silinmez(inputs):
    # Mobil belge kullanıcı gerektirir (CHECK + FK); mevcut kullanıcı koruması bu hedefi de korur.
    url = fresh_database_url()
    with get_connection(url) as conn:
        create_schema(conn)
        _user(conn, "doktor")
        user_id = conn.execute("SELECT id FROM kullanici").fetchone()[0]
        hasta_id = conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('mobil:abc') RETURNING id").fetchone()[0]
        conn.execute(
            """INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi, kaynak, kaydeden_kullanici_id, istek_kimligi)
               VALUES (%s, 'DIGER', 'mobil:istek-1', 'mobil', %s, 'istek-0001')""", (hasta_id, user_id))
        conn.commit()
    with pytest.raises(ValueError):
        run(inputs, url, overwrite=True)
    with get_connection(url) as conn:
        assert conn.execute("SELECT COUNT(*) FROM belge WHERE kaynak = 'mobil'").fetchone()[0] == 1


def test_mobil_rapor_yeniden_kurulumda_tasinir(inputs):
    from datetime import date

    from trsm.mobile_api.patients import create_patient
    from trsm.mobile_api.report_record import save_report

    legacy_url = fresh_database_url()
    with get_connection(legacy_url) as conn:
        create_schema(conn)
        _user(conn, "doktor")
        conn.commit()
        user_id = conn.execute("SELECT id FROM kullanici").fetchone()[0]
        hasta = create_patient(conn, {"ad_soyad": "Deniz Örnekoğlu", "dogum_tarihi": "1984-03-05",
                                      "cinsiyet": "Kadın"}, date(2026, 11, 11))
        save_report(conn, {"istek_kimligi": "istek-0001-abcd", "hasta_id": hasta["id"], "form_kodu": "RH.FR.005",
                           "onerilen_form_kodu": "RH.FR.005", "sayfalar": ["12.03.2024 Sertralin 50 mg başlandı"],
                           "kimlik_onayi": True}, user_id, date(2026, 11, 11))
    report = run(inputs, fresh_database_url(), legacy_database_url=legacy_url)
    assert report["mobil_belge"] == 1
    assert report["mobil_hasta"] == 1


def test_mobil_rapor_ziyaret_tarihleri_ve_raporsuz_hasta_yeniden_kurulumda_korunur(inputs):
    from datetime import date

    from trsm.mobile_api.patients import create_patient
    from trsm.mobile_api.report_record import save_report

    legacy_url = fresh_database_url()
    with get_connection(legacy_url) as conn:
        create_schema(conn)
        _user(conn, "doktor")
        conn.commit()
        user_id = conn.execute("SELECT id FROM kullanici").fetchone()[0]
        hasta = create_patient(conn, {"ad_soyad": "Deniz Örnekoğlu", "dogum_tarihi": "1984-03-05",
                                      "cinsiyet": "Kadın"}, date(2026, 11, 11))
        create_patient(conn, {"ad_soyad": "Raporsuz Örnekoğlu", "dogum_tarihi": "1990-01-02",
                              "cinsiyet": "Erkek"}, date(2026, 11, 11))
        save_report(conn, {"istek_kimligi": "istek-0002-abcd", "hasta_id": hasta["id"], "form_kodu": "RH.FR.005",
                           "onerilen_form_kodu": "RH.FR.005", "rapor_tarihi": "2026-11-01",
                           "sayfalar": ["Giriş notu\n12.03.2024 uyku iyi\n15.04.2024 doz arttı"],
                           "kimlik_onayi": True}, user_id, date(2026, 11, 11))
        before = conn.execute("SELECT tarih, ham_mudahale_metni FROM ziyaret ORDER BY tarih").fetchall()
    target = fresh_database_url()
    report = run(inputs, target, legacy_database_url=legacy_url)
    assert report["mobil_hasta"] == 2
    with get_connection(target) as conn:
        after = conn.execute(
            """SELECT z.tarih, z.ham_mudahale_metni FROM ziyaret z JOIN belge b ON b.id = z.belge_id
               WHERE b.kaynak = 'mobil' ORDER BY z.tarih"""
        ).fetchall()
        assert conn.execute("SELECT COUNT(*) FROM hasta WHERE ad_soyad = 'Raporsuz Örnekoğlu'").fetchone()[0] == 1
    assert len(before) == 3
    assert after == before
