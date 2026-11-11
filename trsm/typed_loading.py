"""Excel satırlarını tür bazlı şemaya (belge → sayfa → ham satır → tür tabloları) yükler.

Her Excel satırı bir `ham_satir` olur; hiçbiri kaybolmaz. Tür tabloları belge bazında
doldurulur. Serbest metin sütunları `deidentify`'dan geçer, kimlik bölümleri atılır.
"""
from collections import defaultdict

import pandas as pd

from trsm.cleaning import parse_tarih
from trsm.document_writer import (  # noqa: F401  (dışarıdan buradan da alınabilir)
    CLINICAL_FORMS,
    _mask,
    _mask_pair,
    _relationship_only,
    _section_date,
    write_document,
)
from trsm.form_parsing import RISK_QUESTIONS
from trsm.page_types import body_page_codes, excel_page_codes, pdf_key, resolve_page_types
from trsm.patient_consolidation import _person_key, build_document_folder_map


def _clean(value):
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    text = str(value)
    return text if text.strip() else None


def _date(value):
    return None if pd.isna(value) else parse_tarih(value)


def _group_documents(pages):
    """Art arda gelen aynı form kodlu sayfaları tek belgede toplar."""
    documents = []
    for page_no, form_code, source in pages:
        if documents and documents[-1]["form_kodu"] == form_code:
            documents[-1]["pages"].append((page_no, source))
        else:
            documents.append({"form_kodu": form_code, "pages": [(page_no, source)]})
    return documents


def load_typed_database(conn, df, header_codes, source_roots):
    folder_map = {pdf_key(k): v for k, v in build_document_folder_map(source_roots).items()}
    df = df.reset_index(drop=True)
    # Boş sayfa numarası, aynı PDF'in Excel sırasındaki önceki satırının sayfasını alır.
    df["Sayfa"] = df.groupby(df["Dosya"].map(pdf_key))["Sayfa"].ffill().fillna(0)
    excel_codes = excel_page_codes(df)
    # Gövde kelimelerine yalnız başlığı da Excel kodu da olmayan sayfalar için bakılır.
    pending = {
        (pdf_key(d), int(p)) for d, p in zip(df["Dosya"], df["Sayfa"])
        if not header_codes.get((pdf_key(d), int(p))) and (pdf_key(d), int(p)) not in excel_codes
    }
    # Başlığı okunamayan sayfaya önceki sayfanın türü TAŞINMAZ (proje sahibinin kararı, 11.11.2026):
    # son kontrolde bu sayfaların 3/10'u form olmayan rapordu. Sayfa `belirsiz` kalır ama ham
    # satırları `ham_satir`de durur, sonradan gözden geçirilebilir. (Şekil benzerliği modeli
    # trsm/page_continuation.py'de hazır; gözden geçirme aracı için saklandı.)
    page_types = resolve_page_types(
        header_codes, excel_codes, body_page_codes(df, only=pending),
        continues=lambda key, page: False,
    )

    report_counts = defaultdict(int)
    # PDF → sayfa → satırlar (Excel sırası korunur).
    pdfs = {}
    for record in df.to_dict("records"):
        key = pdf_key(record["Dosya"])
        pdf = pdfs.setdefault(key, {"display": str(record["Dosya"]), "pages": defaultdict(list)})
        page = int(record["Sayfa"])
        sol, sag = _clean(record["Müdahale"]), _clean(record["Sonuç"])
        sol_mask, sag_mask = _mask_pair(sol, sag, report_counts)
        pdf["pages"][page].append({
            "sol": sol, "sag": sag, "sol_mask": sol_mask, "sag_mask": sag_mask,
            "tarih": _date(record["Tarih"]),
        })

    cur = conn.cursor()
    cur.executemany(
        "INSERT INTO risk_sorusu (kod, bolum, metin) VALUES (%s, %s, %s) ON CONFLICT (kod) DO NOTHING",
        [(code, section, text) for code, (section, text) in RISK_QUESTIONS.items()],
    )
    question_ids = dict(cur.execute("SELECT kod, id FROM risk_sorusu").fetchall())

    report = report_counts
    report["excel_satiri"] = len(df)
    patient_ids = {}
    person_names = {}
    demographics = defaultdict(lambda: {"dogum": set(), "cinsiyet": set()})

    for key, pdf in pdfs.items():
        display = pdf["display"]
        folder = folder_map.get(key)
        if folder is None:
            report["pdf_klasorsuz"] += 1
        person = folder or display
        person_key = _person_key(person)
        person = person_names.setdefault(person_key, person)
        if person not in patient_ids:
            patient_ids[person] = cur.execute(
                "INSERT INTO hasta (dosya_adi) VALUES (%s) RETURNING id", (person,)
            ).fetchone()[0]
        hasta_id = patient_ids[person]
        cur.execute(
            "INSERT INTO hasta_dosya (hasta_id, dosya_adi, kaynak_klasor) VALUES (%s, %s, %s)",
            (hasta_id, display, folder or ""),
        )
        report["pdf"] += 1

        ordered = sorted(pdf["pages"])
        typed_pages = [(p, *page_types.get((key, p), (None, "belirsiz"))) for p in ordered]
        for document in _group_documents([(p, code, src) for p, code, src in typed_pages]):
            _load_document(
                cur, report, demographics, question_ids, hasta_id, display, document, pdf["pages"]
            )

    for person, hasta_id in patient_ids.items():
        info = demographics[hasta_id]
        _write_demographics(cur, hasta_id, info)

    report["hasta"] = len(patient_ids)
    report["dogum_tarihi_bulunan"] = cur.execute(
        "SELECT COUNT(*) FROM hasta WHERE dogum_tarihi IS NOT NULL"
    ).fetchone()[0]
    report["cinsiyet_bulunan"] = cur.execute(
        "SELECT COUNT(*) FROM hasta WHERE cinsiyet IS NOT NULL"
    ).fetchone()[0]
    report["belirsiz_sayfa"] = cur.execute(
        "SELECT COUNT(*) FROM belge_sayfa WHERE tur_kaynagi = 'belirsiz'"
    ).fetchone()[0]
    conn.commit()
    result = {name: 0 for name in (
        "excel_satiri", "ham_satir", "hasta", "pdf", "pdf_klasorsuz", "belge", "belge_sayfa",
        "belirsiz_sayfa", "ziyaret", "hasta_takip_notu", "bakim_plani_satiri", "hasta_bilgi",
        "risk_cevabi", "kilo_olcumu", "ev_ziyareti", "psikoegitim", "dogum_tarihi_bulunan",
        "cinsiyet_bulunan", "etiket_deger_gizlenen",
    )}
    result.update(report)
    return result


def _write_demographics(cur, hasta_id, info):
    for field, source_field, values in (
        ("dogum_tarihi", "dogum_tarihi_kaynagi", info["dogum"]),
        ("cinsiyet", "cinsiyet_kaynagi", info["cinsiyet"]),
    ):
        if len(values) == 1:
            cur.execute(
                f"UPDATE hasta SET {field} = %s, {source_field} = 'form_002' WHERE id = %s",
                (next(iter(values)), hasta_id),
            )
        elif len(values) > 1:
            cur.execute(
                f"UPDATE hasta SET {source_field} = 'form_002_celiski' WHERE id = %s", (hasta_id,)
            )


def _load_document(cur, report, demographics, question_ids, hasta_id, pdf_name, document, pages):
    # Tarih belge içinde ileri doldurulur, belge başında sıfırlanır.
    current = None
    page_rows = []
    for page_no, source in document["pages"]:
        rows = pages[page_no]
        for row in rows:
            current = row["tarih"] or current
            row["dolu_tarih"] = current
        page_rows.append((page_no, source, rows))
    write_document(
        cur, report, hasta_id=hasta_id, form_code=document["form_kodu"], source_name=pdf_name,
        pages=page_rows, question_ids=question_ids, demographics=demographics,
    )
