"""Doktorun onayladığı mobil raporu türüne göre tablolara tek işlemde yazar.

Akış: doğrula → aynı kullanıcının aynı `istek_kimligi` ile açtığı belge varsa onun
özetini döndür (çift dokunma/ağ tekrarı) → her sayfayı `deidentify` ve hastanın kendi
adıyla `mask_names`'ten geçir → `_write_report` → tek `commit`. Hata olursa `rollback`.

Kimlik yalnız `hasta` tablosundadır; buraya yazılan her metin temizlenmiş kopyadır.
Hata iletileri hasta adı ya da rapor metni içermez.
"""
import re
from collections import defaultdict
from datetime import date, datetime, timezone

from psycopg import errors

from trsm.deidentification import deidentify, mask_names
from trsm.document_writer import _mask_pair, risk_question_ids, write_document
from trsm.drug_matching import build_surface_form_index_from_db
from trsm.medication_pipeline import extract_medications_from_text
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.patients import patient_names
from trsm.ocr_rows import page_rows
from trsm.page_types import VALID_CODES
from trsm.symptom_extraction import is_probable_symptom, split_into_phrases

KAYNAK = "mobil"
TUR_KAYNAGI = "mobil_doktor"
DIGER = "DIGER"
FORM_KODLARI = VALID_CODES | {DIGER}
MAX_SAYFA, MAX_KARAKTER, MAX_TOPLAM = 20, 20_000, 100_000
MAX_ISTEK_BAYT = 512 * 1024
_ISTEK_KIMLIGI = re.compile(r"[A-Za-z0-9-]{8,64}")
_UNIQUE_ISTEK = "belge_kullanici_istek_key"
# Özetteki satır sayıları: belgeye doğrudan (belge_id) bağlı tür tabloları.
_BELGE_TABLOLARI = (
    "ziyaret", "hasta_takip_notu", "bakim_plani_satiri", "hasta_bilgi", "risk_cevabi",
    "kilo_olcumu", "ev_ziyareti", "psikoegitim",
)


def extract_clinical(cur, ziyaret_rows, surface_forms):
    """Her ``(ziyaret_id, metin)`` için ilaç ve semptom kaydı yazar; (ilaç adları, semptom sayısı) döner."""
    drugs, symptom_count = [], 0
    for ziyaret_id, text in ziyaret_rows:
        text = text or ""
        meds = extract_medications_from_text(text, surface_forms)
        cur.executemany(
            """INSERT INTO ilac_kullanimi (ziyaret_id, ilac_adi_normalize, ilac_adi_ham, doz, siklik, eslesme_guveni)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            [(ziyaret_id, m["ilac_adi_normalize"], m["ilac_adi_ham"], m["doz"], m["siklik"], m["eslesme_guveni"])
             for m in meds],
        )
        drugs += [m["ilac_adi_normalize"] for m in meds]
        phrases = [p for p in split_into_phrases(text) if is_probable_symptom(p, surface_forms)]
        cur.executemany(
            "INSERT INTO semptom_kaydi (ziyaret_id, ifade_ham, kategori) VALUES (%s, %s, %s)",
            [(ziyaret_id, phrase, None) for phrase in phrases],
        )
        symptom_count += len(phrases)
    return drugs, symptom_count


def validate_pages(pages):
    if (not isinstance(pages, list) or not 1 <= len(pages) <= MAX_SAYFA
            or not all(isinstance(p, str) and p.strip() and len(p) <= MAX_KARAKTER for p in pages)):
        raise RecordError("sayfa_gecersiz", f"1–{MAX_SAYFA} sayfa metni gerekli (sayfa başına en fazla {MAX_KARAKTER} karakter).")
    if sum(len(p) for p in pages) > MAX_TOPLAM:
        raise RecordError("sayfa_gecersiz", f"Toplam metin en fazla {MAX_TOPLAM} karakter olabilir.")
    return pages


def _validate(conn, body, today):
    if not isinstance(body, dict):
        body = {}
    key = body.get("istek_kimligi")
    if not isinstance(key, str) or not _ISTEK_KIMLIGI.fullmatch(key):
        raise RecordError("istek_gecersiz", "İstek kimliği 8–64 karakter (harf, rakam, tire) olmalı.")
    if body.get("kimlik_onayi") is not True:
        raise RecordError("onay_gerekli", "Metinde kimlik bilgisi kalmadığını onaylayın.")
    form_code = body.get("form_kodu")
    suggested = body.get("onerilen_form_kodu")
    # Önce tür kontrolü: liste/sözlük gibi değerler kümede aranınca TypeError verirdi.
    if (not isinstance(form_code, str) or form_code not in FORM_KODLARI
            or (suggested is not None and (not isinstance(suggested, str) or suggested not in FORM_KODLARI))):
        raise RecordError("tur_gecersiz", "Form türü geçersiz.")
    pages = validate_pages(body.get("sayfalar"))
    raw_date = body.get("rapor_tarihi") or today.isoformat()
    try:
        report_date = date.fromisoformat(raw_date) if isinstance(raw_date, str) else None
    except ValueError:
        report_date = None
    if report_date is None or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
        raise RecordError("tarih_gecersiz", "Rapor tarihi YYYY-AA-GG biçiminde olmalı.")
    if report_date > today:
        raise RecordError("tarih_gecersiz", "Rapor tarihi ileri bir tarih olamaz.")
    hasta_id = body.get("hasta_id")
    if (not isinstance(hasta_id, int) or isinstance(hasta_id, bool)
            or conn.execute("SELECT 1 FROM hasta WHERE id = %s", (hasta_id,)).fetchone() is None):
        raise RecordError("hasta_yok", "Hasta bulunamadı.")
    return {
        "istek_kimligi": key, "hasta_id": hasta_id, "form_kodu": form_code,
        "onerilen_form_kodu": suggested, "rapor_tarihi": report_date.isoformat(), "sayfalar": pages,
    }


def _find_existing(cur, user_id, data):
    """Yalnız bu kullanıcının aynı kimlikli belgesi; başka kullanıcının aynı kimliği yeni istektir.

    Aynı kimlik farklı hasta ya da türle gelirse bu bir tekrar değildir: başka belgenin özeti
    döndürülmez ve yeni rapor sessizce kaybolmaz, `istek_cakismasi` hatası verilir.
    """
    row = cur.execute(
        "SELECT id, hasta_id, form_kodu FROM belge WHERE kaydeden_kullanici_id = %s AND istek_kimligi = %s",
        (user_id, data["istek_kimligi"]),
    ).fetchone()
    if row is None:
        return None
    belge_id, hasta_id, form_code = row
    if hasta_id != data["hasta_id"] or form_code != data["form_kodu"]:
        raise RecordError("istek_cakismasi", "Bu istek kimliği başka bir rapor için kullanılmış; yeni bir kimlikle tekrar deneyin.")
    return belge_id


def _summary(cur, belge_id, removed, repeated):
    """Özeti veritabanından kurar; ilk cevap ve tekrar cevabı aynı yoldan geçer."""
    form_code, form_name = cur.execute(
        "SELECT b.form_kodu, f.ad FROM belge b LEFT JOIN form_turu f ON f.kod = b.form_kodu WHERE b.id = %s",
        (belge_id,),
    ).fetchone()
    tables = {
        "belge_sayfa": cur.execute("SELECT COUNT(*) FROM belge_sayfa WHERE belge_id = %s", (belge_id,)).fetchone()[0],
        "ham_satir": cur.execute(
            "SELECT COUNT(*) FROM ham_satir h JOIN belge_sayfa s ON s.id = h.belge_sayfa_id WHERE s.belge_id = %s",
            (belge_id,),
        ).fetchone()[0],
    }
    for table in _BELGE_TABLOLARI:
        count = cur.execute(f"SELECT COUNT(*) FROM {table} WHERE belge_id = %s", (belge_id,)).fetchone()[0]
        if count:
            tables[table] = count
    drugs = [r[0] for r in cur.execute(
        """SELECT DISTINCT i.ilac_adi_normalize FROM ilac_kullanimi i JOIN ziyaret z ON z.id = i.ziyaret_id
           WHERE z.belge_id = %s ORDER BY 1""", (belge_id,)
    ).fetchall()]
    symptoms = cur.execute(
        "SELECT COUNT(*) FROM semptom_kaydi s JOIN ziyaret z ON z.id = s.ziyaret_id WHERE z.belge_id = %s",
        (belge_id,),
    ).fetchone()[0]
    return {
        "belge_id": belge_id, "form_kodu": form_code, "form_adi": form_name, "tablolar": tables,
        "ilaclar": drugs, "semptom_sayisi": symptoms, "kayit_oncesi_temizlenen": removed,
        "tekrar": repeated,
    }


def _rows_for_page(text, form_code, report_date, report):
    rows = page_rows(text, form_code, report_date)
    if not rows:
        # Örn. yalnız tarih satırı olan klinik sayfa: metin kaybolmasın, tek satır olarak yazılır.
        rows = [{"sol": text.strip(), "sag": None, "tarih": None}]
    current = report_date
    for row in rows:
        row["sol_mask"], row["sag_mask"] = _mask_pair(row["sol"], row["sag"], report)
        # Tarihsiz satırlar belge içinde önceki tarihi (başta rapor tarihini) alır.
        current = row["tarih"] or current
        row["dolu_tarih"] = current
    return rows


def _write_report(
    cur, *, hasta_id, form_kodu, onerilen_form_kodu, rapor_tarihi, sayfalar,
    kaydeden_kullanici_id, istek_kimligi, kayit_zamani, surface_forms, gonderen_kullanici_id=None,
):
    """Temizlenmiş sayfa metinlerini yazar ve ilaç/semptom çıkarır; commit etmez.

    `sayfalar` çağıran tarafından kimliksizleştirilmiş olmalıdır. Özet sözlüğü döner.
    """
    report = defaultdict(int)
    pages = [
        (no, TUR_KAYNAGI, _rows_for_page(text, form_kodu, rapor_tarihi, report))
        for no, text in enumerate(sayfalar, start=1)
    ]
    if onerilen_form_kodu is None:
        decision = None
    else:
        decision = "sistem_onayli" if onerilen_form_kodu == form_kodu else "doktor_degistirdi"
    belge_id = write_document(
        cur, report, hasta_id=hasta_id, form_code=form_kodu, source_name=f"mobil:{istek_kimligi}",
        pages=pages, question_ids=risk_question_ids(cur) if form_kodu == "RH.FR.004" else {},
        belge_fields={
            "kaynak": KAYNAK, "kaydeden_kullanici_id": kaydeden_kullanici_id, "kayit_zamani": kayit_zamani,
            "onerilen_form_kodu": onerilen_form_kodu, "tur_belirleme": decision, "istek_kimligi": istek_kimligi,
            "gonderen_kullanici_id": gonderen_kullanici_id,
        },
    )
    # Belge tarihi rapor tarihidir (write_document ilk satır tarihini yazar).
    cur.execute("UPDATE belge SET tarih = %s WHERE id = %s", (rapor_tarihi, belge_id))
    visits = cur.execute(
        """SELECT id, concat_ws(E'\\n', ham_mudahale_metni, NULLIF(ham_sonuc_metni, ''))
           FROM ziyaret WHERE belge_id = %s ORDER BY id""",
        (belge_id,),
    ).fetchall()
    drugs, symptom_count = extract_clinical(cur, visits, surface_forms)
    return {"belge_id": belge_id, "tablolar": dict(report), "ilaclar": sorted(set(drugs)),
            "semptom_sayisi": symptom_count}


def _clean_pages(conn, hasta_id, pages):
    names = patient_names(conn, hasta_id)
    removed = defaultdict(int)
    cleaned = []
    for page in pages:
        result = deidentify(page)
        text, name_count = mask_names(result["metin"], names)
        for kind, count in result["temizlenen"].items():
            removed[kind] += count
        if name_count:
            removed["ad"] += name_count
        cleaned.append(text)
    return cleaned, dict(removed)


def save_report(conn, body, user_id, today, *, gonderen_kullanici_id=None, before_commit=None):
    """`user_id` doğrulanmış oturumdan gelir, asla istek gövdesinden alınmaz."""
    cur = conn.cursor()
    try:
        data = _validate(conn, body, today)
    except RecordError:
        conn.rollback()  # hasta aramasının açtığı işlem açık kalmasın
        raise
    try:
        existing = _find_existing(cur, user_id, data)
        if existing is not None:
            summary = _summary(cur, existing, {}, True)
            conn.rollback()
            return summary
        # Doktor metni düzenlemiş olabilir; kayıttan önce temizlik yeniden yapılır.
        cleaned, removed = _clean_pages(conn, data["hasta_id"], data["sayfalar"])
        written = _write_report(
            cur, hasta_id=data["hasta_id"], form_kodu=data["form_kodu"],
            onerilen_form_kodu=data["onerilen_form_kodu"], rapor_tarihi=data["rapor_tarihi"],
            sayfalar=cleaned, kaydeden_kullanici_id=user_id, istek_kimligi=data["istek_kimligi"],
            kayit_zamani=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            surface_forms=build_surface_form_index_from_db(conn),
            gonderen_kullanici_id=gonderen_kullanici_id,
        )
        summary = _summary(cur, written["belge_id"], removed, False)
        if before_commit is not None:
            before_commit(cur, written["belge_id"])
        conn.commit()
        return summary
    except errors.UniqueViolation as exc:
        conn.rollback()
        if exc.diag.constraint_name != _UNIQUE_ISTEK:
            raise
        # Eşzamanlı aynı istek aramayı geçti; kazanan belgenin özeti döner.
        try:
            existing = _find_existing(cur, user_id, data)
            if existing is None:
                raise
            return _summary(cur, existing, {}, True)
        finally:
            conn.rollback()  # bu dalda hata olsa da işlem açık kalmaz
    except Exception:
        conn.rollback()
        raise
