"""Örneklerin hepsi uydurmadır."""
from contextlib import closing
from datetime import date

import pytest

from tests.pg import fresh_database_url
from trsm.db import create_schema, get_connection
from trsm.deidentification import mask_names
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.patients import create_patient, patient_names

BUGUN = date(2026, 11, 11)


@pytest.fixture
def conn():
    with closing(get_connection(fresh_database_url())) as connection:
        create_schema(connection)
        yield connection


def _body(**extra):
    return {"ad_soyad": "Ayşe Örnek", "dogum_tarihi": "1984-03-05", "cinsiyet": "Kadın", **extra}


def test_hasta_olustur(conn):
    sonuc = create_patient(conn, _body(), BUGUN)
    assert sonuc == {"id": sonuc["id"], "ad": "Ayşe Örnek", "cinsiyet": "Kadın", "yas": 42, "yinelenen": False}
    row = conn.execute(
        "SELECT ad_soyad, dosya_adi, dogum_tarihi, cinsiyet, cinsiyet_kaynagi, dogum_tarihi_kaynagi FROM hasta WHERE id = %s",
        (sonuc["id"],),
    ).fetchone()
    assert row[0] == "Ayşe Örnek" and row[1].startswith("mobil:")
    assert row[2:] == ("05.03.1984", "Kadın", "mobil", "mobil")
    assert patient_names(conn, sonuc["id"]) == ["Ayşe Örnek"]


def test_ayni_ad_ve_dogum_uyarir(conn):
    ilk = create_patient(conn, _body(), BUGUN)
    with pytest.raises(RecordError) as hata:
        create_patient(conn, _body(ad_soyad="AYŞE ÖRNEK"), BUGUN)
    assert hata.value.code == "hasta_var" and hata.value.hasta_id == ilk["id"]
    assert "Ayşe" not in str(hata.value)
    ikinci = create_patient(conn, _body(yine_de_ekle=True), BUGUN)
    assert ikinci["id"] != ilk["id"] and ikinci["yinelenen"] is False


def test_arsivdeki_ayni_ad_uyarir(conn):
    arsiv = conn.execute("INSERT INTO hasta (dosya_adi) VALUES ('Ayşe Örnek') RETURNING id").fetchone()[0]
    with pytest.raises(RecordError) as hata:
        create_patient(conn, _body(), BUGUN)
    assert hata.value.hasta_id == arsiv
    assert patient_names(conn, arsiv) == ["Ayşe Örnek"]


def test_ayni_ad_farkli_dogum_uyarmaz(conn):
    create_patient(conn, _body(), BUGUN)
    create_patient(conn, _body(dogum_tarihi="1990-01-01"), BUGUN)


def test_gecersiz_hasta_bilgisi(conn):
    for degisim, kod in [
        ({"ad_soyad": "Ayşe"}, "ad_gecersiz"),
        ({"dogum_tarihi": "2027-01-01"}, "dogum_tarihi_gecersiz"),
        ({"dogum_tarihi": "05.03.1984"}, "dogum_tarihi_gecersiz"),
        ({"cinsiyet": "X"}, "cinsiyet_gecersiz"),
    ]:
        with pytest.raises(RecordError) as hata:
            create_patient(conn, _body(**degisim), BUGUN)
        assert hata.value.code == kod
    assert conn.execute("SELECT count(*) FROM hasta").fetchone()[0] == 0
