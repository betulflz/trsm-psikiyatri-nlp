import pandas as pd
import pytest

from tests.pg import fresh_connection
from trsm.db import create_schema
from trsm.page_types import pdf_key
from trsm.typed_loading import load_typed_database

TYPE_TABLES = (
    "hasta_takip_notu", "bakim_plani_satiri", "hasta_bilgi", "risk_cevabi",
    "kilo_olcumu", "ev_ziyareti", "psikoegitim",
)


def make_roots(tmp_path, folders):
    """folders: {kisi_klasoru: [pdf adı, ...]} -> boş PDF dosyaları."""
    for folder, names in folders.items():
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        for name in names:
            (tmp_path / folder / name).write_bytes(b"")
    return [str(tmp_path)]


def make_df(rows):
    """rows: (dosya, sayfa, tarih, müdahale, sonuç)"""
    return pd.DataFrame(rows, columns=["Dosya", "Sayfa", "Tarih", "Müdahale", "Sonuç"])


def header(dosya, codes):
    """codes: {sayfa: kod}"""
    return {(pdf_key(dosya), page): code for page, code in codes.items()}


def load(tmp_path, rows, header_codes, folders=None):
    folders = folders or {"Kisi1": sorted({r[0] for r in rows})}
    roots = make_roots(tmp_path, folders)
    conn = fresh_connection()
    create_schema(conn)
    report = load_typed_database(conn, make_df(rows), header_codes, roots)
    return conn, report


def test_satir_sayisi_korunur(tmp_path):
    rows = [("a.pdf", 1, None, f"not {i}", "x") for i in range(12)]
    conn, report = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.005"}))
    assert conn.execute("SELECT COUNT(*) FROM ham_satir").fetchone()[0] == 12
    assert report["excel_satiri"] == report["ham_satir"] == 12


def test_satir_kaybolmaz_eslesmeyen_sayfa(tmp_path):
    rows = [
        ("a.pdf", 1, None, "Sertralin 50 mg", "devam"),
        ("a.pdf", 2, None, "eşleşmeyen sayfa metni", "x"),
    ]
    conn, report = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.005"}))
    assert conn.execute("SELECT COUNT(*) FROM ham_satir").fetchone()[0] == 2
    form_kodu, kaynak = conn.execute(
        """SELECT b.form_kodu, bs.tur_kaynagi FROM belge_sayfa bs
           JOIN belge b ON b.id = bs.belge_id WHERE bs.sayfa_no = 2"""
    ).fetchone()
    assert form_kodu is None and kaynak == "belirsiz"
    assert report["belirsiz_sayfa"] == 1


def test_ziyaret_yalniz_005_001(tmp_path):
    rows = [
        ("a.pdf", 1, None, "Intihar düşüncesi var mı", "HAYIR"),
        ("a.pdf", 2, None, "170", "80"),
        ("a.pdf", 3, None, "YAYIN TARIHI", None),
        ("a.pdf", 3, None, "Sertralin 50 mg", "devam"),
        ("a.pdf", 4, None, "MEVCUT DURUM", None),
        ("a.pdf", 4, None, "Uyku sorunu", "izlenecek"),
    ]
    codes = {1: "RH.FR.004", 2: "RH.FR.003", 3: "RH.FR.005", 4: "RH.FR.001"}
    conn, report = load(tmp_path, rows, header("a.pdf", codes))
    texts = {r[0] for r in conn.execute("SELECT ham_mudahale_metni FROM ziyaret").fetchall()}
    assert texts == {"Sertralin 50 mg", "Uyku sorunu"}
    assert report["ziyaret"] == 2
    assert conn.execute("SELECT COUNT(*) FROM hasta_takip_notu").fetchone()[0] == 1
    kaynak = conn.execute("SELECT DISTINCT kaynak_dosya_adi FROM ziyaret").fetchall()
    assert kaynak == [("a.pdf",)]


def test_tarih_belge_sinirini_asmaz(tmp_path):
    rows = [
        ("a.pdf", 1, "01.02.2023", "Doğum Tarihi: 05.03.1980", None),
        ("a.pdf", 2, None, "Sertralin 50 mg", "devam"),
    ]
    conn, _ = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.002", 2: "RH.FR.005"}))
    assert conn.execute("SELECT tarih FROM ziyaret").fetchone() == (None,)


def test_tarih_belge_icinde_ileri_doldurulur(tmp_path):
    rows = [
        ("a.pdf", 1, "01.02.2023", "Sertralin 50 mg", "devam"),
        ("a.pdf", 1, None, "Olanzapin 5 mg", "devam"),
    ]
    conn, _ = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.005"}))
    dates = {r[0] for r in conn.execute("SELECT tarih FROM ziyaret").fetchall()}
    assert dates == {"2023-02-01"}


def test_kimlik_tur_tablolarina_girmez(tmp_path):
    rows = [
        ("a.pdf", 1, None, "Adı Soyadı: Ayşe Örnek", "TC Kimlik No : 12345678901"),
        ("a.pdf", 1, None, "Cep: 0532 111 22 33", "Meslek: öğretmen"),
        ("a.pdf", 2, None, "HASTANIN ADI VE SOYADI", "Ayşe Örnek"),
        ("a.pdf", 2, None, "İLETİŞİM TELEFONU", "0532 111 22 33"),
        ("a.pdf", 2, None, "ZİYARETİN KAPSAMI", "ilaç kontrolü"),
    ]
    conn, _ = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.002", 2: "RH.FR.006"}))
    for table in (*TYPE_TABLES, "ziyaret"):
        columns = [
            r[0] for r in conn.execute(
                """SELECT column_name FROM information_schema.columns
                   WHERE table_schema = current_schema() AND table_name = %s
                     AND data_type = 'text'""",
                (table,),
            ).fetchall()
        ]
        for column in columns:
            for (value,) in conn.execute(f"SELECT {column} FROM {table}").fetchall():
                for secret in ("12345678901", "0532", "Ayşe Örnek"):
                    assert secret not in (value or ""), (table, column)
    assert "12345678901" not in " ".join(
        v or "" for (v,) in conn.execute("SELECT sag_metin FROM ham_satir").fetchall()
    )
    assert conn.execute("SELECT kapsam FROM ev_ziyareti").fetchone() == ("ilaç kontrolü",)


def test_serbest_metin_sutunlari_maskelenir(tmp_path):
    rows = [
        ("a.pdf", 1, None, "HASTA DIŞINDA GÖRÜŞÜLEN", "Tel: 0532 111 22 33 Ayşe Hanım"),
        ("a.pdf", 1, None, "ÖNERİ", "Tel: 0532 111 22 33 kontrol"),
        ("a.pdf", 2, None, "Meslek: Ayşe Hanım 0532 111 22 33", None),
    ]
    conn, _ = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.006", 2: "RH.FR.002"}))
    gorusulen, oneri = conn.execute("SELECT gorusulen_kisi, oneri FROM ev_ziyareti").fetchone()
    meslek = conn.execute("SELECT meslek FROM hasta_bilgi").fetchone()[0]
    for value in (gorusulen, oneri, meslek):
        assert "0532" not in (value or "") and "Ayşe Hanım" not in (value or "")


def test_ayni_klasor_tek_hasta(tmp_path):
    rows = [("a.pdf", 1, None, "not", "x"), ("b.pdf", 1, None, "not", "x")]
    codes = {**header("a.pdf", {1: "RH.FR.005"}), **header("b.pdf", {1: "RH.FR.005"})}
    conn, report = load(tmp_path, rows, codes, folders={"Kisi1": ["a.pdf", "b.pdf"]})
    assert conn.execute("SELECT COUNT(*) FROM hasta").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM hasta_dosya").fetchone()[0] == 2
    assert conn.execute("SELECT dosya_adi FROM hasta").fetchone() == ("Kisi1",)
    assert report["hasta"] == 1 and report["pdf"] == 2


def test_klasorsuz_pdf_kendi_hastasi(tmp_path):
    rows = [("yok.pdf", 1, None, "not", "x")]
    conn, report = load(
        tmp_path, rows, header("yok.pdf", {1: "RH.FR.005"}), folders={"Kisi1": ["a.pdf"]}
    )
    assert report["pdf_klasorsuz"] == 1
    assert conn.execute("SELECT dosya_adi FROM hasta").fetchone() == ("yok.pdf",)


def test_ayni_pdf_iki_klasorde_hata(tmp_path):
    rows = [("a.pdf", 1, None, "not", "x")]
    with pytest.raises(ValueError):
        load(tmp_path, rows, header("a.pdf", {1: "RH.FR.005"}),
             folders={"K1": ["a.pdf"], "K2": ["a.pdf"]})


def test_demografi_form_002(tmp_path):
    rows = [
        ("a.pdf", 1, None, "Doğum Tarihi: 05.03.1980", "☑ Kadın"),
    ]
    conn, report = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.002"}))
    assert conn.execute(
        "SELECT dogum_tarihi, cinsiyet, dogum_tarihi_kaynagi, cinsiyet_kaynagi FROM hasta"
    ).fetchone() == ("05.03.1980", "Kadın", "form_002", "form_002")
    assert report["dogum_tarihi_bulunan"] == 1 and report["cinsiyet_bulunan"] == 1


def test_demografi_celiski_yazilmaz(tmp_path):
    rows = [
        ("a.pdf", 1, None, "Doğum Tarihi: 05.03.1980", "☑ Kadın"),
        ("b.pdf", 1, None, "Doğum Tarihi: 07.08.1975", "☑ Kadın"),
    ]
    codes = {**header("a.pdf", {1: "RH.FR.002"}), **header("b.pdf", {1: "RH.FR.002"})}
    conn, _ = load(tmp_path, rows, codes, folders={"Kisi1": ["a.pdf", "b.pdf"]})
    assert conn.execute(
        "SELECT dogum_tarihi, dogum_tarihi_kaynagi, cinsiyet, cinsiyet_kaynagi FROM hasta"
    ).fetchone() == (None, "form_002_celiski", "Kadın", "form_002")


def test_risk_ve_kilo_dolar(tmp_path):
    rows = [
        ("a.pdf", 1, None, "İntihar düşüncesi var mı", "HAYIR"),
        ("a.pdf", 2, "03.04.2023", "170", "80"),
    ]
    conn, report = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.004", 2: "RH.FR.003"}))
    assert conn.execute(
        "SELECT rs.kod, rc.cevap FROM risk_cevabi rc JOIN risk_sorusu rs ON rs.id = rc.soru_id"
    ).fetchall() == [("intihar_dusuncesi", "HAYIR")]
    assert conn.execute("SELECT tarih, boy_cm, kilo_kg FROM kilo_olcumu").fetchall() == [
        ("2023-04-03", 170.0, 80.0)
    ]
    assert report["risk_cevabi"] == 1 and report["kilo_olcumu"] == 1


def test_bakim_plani_ev_ziyareti_psikoegitim(tmp_path):
    rows = [
        ("a.pdf", 1, None, "MEVCUT DURUM", "uykusuz"),
        ("a.pdf", 2, None, "Tarih ve saat: 12.03.2023", None),
        ("a.pdf", 2, None, "BAKIM PLANI", "ilaç takibi"),
        ("a.pdf", 3, None, "Eğitim konuları", "ilaç uyumu"),
    ]
    codes = {1: "RH.FR.001", 2: "RH.FR.006", 3: "RH.FR.010"}
    conn, report = load(tmp_path, rows, header("a.pdf", codes))
    assert conn.execute("SELECT mevcut_durum FROM bakim_plani_satiri").fetchall() == [("uykusuz",)]
    assert conn.execute("SELECT tarih, bakim_plani FROM ev_ziyareti").fetchall() == [
        ("2023-03-12", "ilaç takibi")
    ]
    assert conn.execute("SELECT egitim_konulari FROM psikoegitim").fetchall() == [("ilaç uyumu",)]
    assert report["bakim_plani_satiri"] == report["ev_ziyareti"] == report["psikoegitim"] == 1


def test_belge_gruplama(tmp_path):
    rows = [
        ("a.pdf", 1, None, "n", "x"), ("a.pdf", 2, None, "n", "x"),
        ("a.pdf", 3, None, "n", "x"), ("a.pdf", 4, None, "n", "x"),
    ]
    codes = {1: "RH.FR.005", 2: "RH.FR.005", 3: "RH.FR.004", 4: "RH.FR.005"}
    conn, report = load(tmp_path, rows, header("a.pdf", codes))
    assert conn.execute(
        "SELECT form_kodu, ilk_sayfa, son_sayfa FROM belge ORDER BY ilk_sayfa"
    ).fetchall() == [("RH.FR.005", 1, 2), ("RH.FR.004", 3, 3), ("RH.FR.005", 4, 4)]
    assert report["belge"] == 3 and report["belge_sayfa"] == 4


def test_etiket_ve_deger_ayri_hucrede_maskelenir(tmp_path):
    rows = [
        ("a.pdf", 1, None, "Hasta adı soyadı", "Ayşe Örnek"),
        ("a.pdf", 1, None, "Telefon", "0532 111 22 33"),
        ("a.pdf", 1, None, "Tel görüşmesi", "yapıldı"),
    ]
    conn, _ = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.005"}))
    ham = conn.execute("SELECT sol_metin, sag_metin FROM ham_satir ORDER BY id").fetchall()
    assert ham[0] == ("Hasta adı soyadı", "[GİZLİ]")
    assert ham[1][1] == "[GİZLİ]"
    assert ham[2] == ("Tel görüşmesi", "yapıldı")  # bu bir etiket değil, klinik not
    sonuc = [r[0] for r in conn.execute("SELECT ham_sonuc_metni FROM ziyaret ORDER BY id").fetchall()]
    assert "Ayşe" not in " ".join(s or "" for s in sonuc) and "0532" not in " ".join(s or "" for s in sonuc)
    notes = conn.execute("SELECT sonuc FROM hasta_takip_notu ORDER BY id").fetchall()
    assert all("Ayşe" not in (n[0] or "") and "0532" not in (n[0] or "") for n in notes)


def test_bos_sayfa_ve_nat_yuklemeyi_cokertmez(tmp_path):
    rows = [
        ("a.pdf", 1, "01.02.2023", "Sertralin 50 mg", "devam"),
        ("a.pdf", float("nan"), pd.NaT, "RH.FR.005 Olanzapin", "devam"),
    ]
    conn, report = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.005"}))
    assert report["ham_satir"] == 2
    # Boş sayfa numarası, Excel sırasındaki önceki satırın sayfasını alır.
    assert conn.execute("SELECT COUNT(*) FROM belge_sayfa").fetchone()[0] == 1


def test_klasor_adi_bosluk_farki_ayni_hasta(tmp_path):
    rows = [("a.pdf", 1, None, "n", "x"), ("b.pdf", 1, None, "n", "x")]
    codes = {**header("a.pdf", {1: "RH.FR.005"}), **header("b.pdf", {1: "RH.FR.005"})}
    conn, report = load(tmp_path, rows, codes,
                        folders={"Ayşe Örnek": ["a.pdf"], "Ayşe  Örnek": ["b.pdf"]})
    assert report["hasta"] == 1 and report["pdf"] == 2


def test_bosluklu_pdf_adi_klasorle_eslesir(tmp_path):
    rows = [("x .pdf", 1, None, "n", "x")]
    conn, report = load(tmp_path, rows, header("x .pdf", {1: "RH.FR.005"}), folders={"K": ["x.pdf"]})
    assert report["pdf_klasorsuz"] == 0 and conn.execute("SELECT dosya_adi FROM hasta").fetchone() == ("K",)


def test_cok_kelimeli_klinik_hucre_gizlenmez():
    from trsm.typed_loading import _mask_pair

    assert _mask_pair("Hasta ve eşi", "Lustral 50 mg")[1] == "Lustral 50 mg"
    assert _mask_pair("Hasta ve eşi ile görüşüldü, yakını", "Lustral 50 mg")[1] == "Lustral 50 mg"
    assert _mask_pair("Kontrol için telefonla aranacak cep", "Lustral 50 mg")[1] == "Lustral 50 mg"
    assert _mask_pair("Hasta adı soyadı", "Ayşe Örnek")[1] == "[GİZLİ]"
    assert _mask_pair("ADI SOYADI", "Ayşe Örnek")[1] == "[GİZLİ]"


def test_gizlenen_etiket_deger_sayilir(tmp_path):
    rows = [("a.pdf", 1, None, "Hasta adı soyadı", "Ayşe Örnek"), ("a.pdf", 1, None, "not", "x")]
    _, report = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.005"}))
    assert report["etiket_deger_gizlenen"] == 1


def test_gorusulen_kisi_yalniz_yakinlik(tmp_path):
    rows = [("a.pdf", 1, None, "HASTA DIŞINDA GÖRÜŞÜLEN", "Annesi Fatma Örnek ve komşusu")]
    conn, _ = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.006"}))
    value = conn.execute("SELECT gorusulen_kisi FROM ev_ziyareti").fetchone()[0]
    assert value == "anne, komşu"


def test_basliksiz_sayfa_govdeden_tur_alir(tmp_path):
    rows = [
        ("a.pdf", 1, None, "Sertralin 50 mg", "devam"),
        ("a.pdf", 2, None, "İntihar düşüncesi var mı", "HAYIR"),
        ("a.pdf", 2, None, "Silahlara erişimi var mı", "HAYIR"),
        ("a.pdf", 2, None, "Kendine zarar verme planı ya da niyeti var mı", "HAYIR"),
        ("a.pdf", 3, None, "Meslek: öğretmen", None),  # tek etiket: 002 imzası değil
    ]
    conn, _ = load(tmp_path, rows, header("a.pdf", {1: "RH.FR.005", 2: None, 3: None}))
    got = dict(conn.execute(
        """SELECT bs.sayfa_no, b.form_kodu || '|' || bs.tur_kaynagi FROM belge_sayfa bs
           JOIN belge b ON b.id = bs.belge_id""").fetchall())
    assert got[2] == "RH.FR.004|govde_kelime"
    # Tek etiket imza sayılmaz. Devam kuralı eğitilemeyecek kadar az çift var -> tahmin yok.
    assert got[3] is None or got[3].endswith("|belirsiz")


def test_cikarimla_bulunan_002_demografiyi_yazmaz(tmp_path):
    rows = [("a.pdf", 1, None, "Doğum Tarihi: 05.03.1980 Meslek: x Eğitim: y Gelir: z", "☑ Kadın")]
    conn, _ = load(tmp_path, rows, header("a.pdf", {1: None}))
    assert conn.execute("SELECT form_kodu FROM belge").fetchone() == ("RH.FR.002",)
    assert conn.execute("SELECT dogum_tarihi FROM hasta_bilgi").fetchone() == ("05.03.1980",)
    assert conn.execute("SELECT dogum_tarihi, cinsiyet FROM hasta").fetchone() == (None, None)
