"""Doktorun onayladığı OCR metnini kimliksiz bir hasta kaydı olarak yazar.

Sunucuda ad, TC, dosya numarası ya da tam doğum tarihi tutulmaz. Hasta rastgele bir
koddan ibarettir; kodun kime ait olduğunu yalnızca doktor bilir. Yaş, doğum yılına
yuvarlanır (1 Temmuz kabulü), böylece mevcut yaş hesabı ve analizler değişmeden çalışır.
"""
import secrets

from psycopg import errors
from datetime import date

from trsm.deidentification import deidentify
from trsm.drug_matching import build_surface_form_index_from_db
from trsm.mobile_api.errors import RecordError  # noqa: F401  (blueprint buradan içe aktarıyor)
from trsm.mobile_api.report_record import extract_clinical, validate_pages

KAYNAK = "mobil_anonim"
CINSIYETLER = {"K": "Kadın", "E": "Erkek"}
MIN_YAS, MAX_YAS = 15, 100


def validate(body, today):
    if not isinstance(body, dict):
        body = {}
    if body.get("kimlik_onayi") is not True:
        raise RecordError("onay_gerekli", "Metinde kimlik bilgisi kalmadığını onaylayın.")
    yas = body.get("yas")
    if not isinstance(yas, int) or isinstance(yas, bool) or not MIN_YAS <= yas <= MAX_YAS:
        raise RecordError("yas_gecersiz", f"Yaş {MIN_YAS}–{MAX_YAS} arasında bir sayı olmalı.")
    cinsiyet = CINSIYETLER.get(body.get("cinsiyet"))
    if cinsiyet is None:
        raise RecordError("cinsiyet_gecersiz", "Cinsiyet K ya da E olmalı.")
    pages = validate_pages(body.get("sayfalar"))
    raw_date = body.get("ziyaret_tarihi") or today.isoformat()
    try:
        visit_date = date.fromisoformat(raw_date)
    except (TypeError, ValueError):
        raise RecordError("tarih_gecersiz", "Ziyaret tarihi YYYY-AA-GG biçiminde olmalı.") from None
    if visit_date > today:
        raise RecordError("tarih_gecersiz", "Ziyaret tarihi ileri bir tarih olamaz.")
    return yas, cinsiyet, pages, visit_date


def save_anonymous_record(conn, body, today):
    yas, cinsiyet, pages, visit_date = validate(body, today)
    # Doktor metni düzenlemiş olabilir; kayıttan önce temizlik yeniden yapılır.
    cleaned = [deidentify(page) for page in pages]
    surface_forms = build_surface_form_index_from_db(conn)
    birth = f"01.07.{visit_date.year - yas}"

    cur = conn.cursor()
    for attempt in range(3):
        code = "ANON-" + secrets.token_hex(6).upper()
        try:
            cur.execute(
                """INSERT INTO hasta (dosya_adi, cinsiyet, dogum_tarihi, cinsiyet_kaynagi, dogum_tarihi_kaynagi)
                   VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                (code, cinsiyet, birth, KAYNAK, KAYNAK + "_yas"),
            )
            break
        except errors.UniqueViolation:
            conn.rollback()
            if attempt == 2:
                raise
    hasta_id = cur.fetchone()[0]
    drugs, symptom_count, removed = [], 0, {}
    for page_no, page in enumerate(cleaned, start=1):
        text = page["metin"]
        for kind, count in page["temizlenen"].items():
            removed[kind] = removed.get(kind, 0) + count
        cur.execute(
            """INSERT INTO ziyaret (hasta_id, tarih, sayfa_no, kaynak_dosya_adi, ham_mudahale_metni)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (hasta_id, visit_date.isoformat(), page_no, KAYNAK, text),
        )
        ziyaret_id = cur.fetchone()[0]
        page_drugs, page_symptoms = extract_clinical(cur, [(ziyaret_id, text)], surface_forms)
        drugs += page_drugs
        symptom_count += page_symptoms
    conn.commit()
    return {
        "kod": code,
        "ziyaret_sayisi": len(cleaned),
        "ilaclar": sorted(set(drugs)),
        "semptom_sayisi": symptom_count,
        "kayit_oncesi_temizlenen": removed,
    }
