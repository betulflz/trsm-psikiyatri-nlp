"""Excel satırlarını tür bazlı şemaya (belge → sayfa → ham satır → tür tabloları) yükler.

Her Excel satırı bir `ham_satir` olur; hiçbiri kaybolmaz. Tür tabloları belge bazında
doldurulur. Serbest metin sütunları `deidentify`'dan geçer, kimlik bölümleri atılır.
"""
import re
from collections import defaultdict

import pandas as pd

from trsm.cleaning import parse_tarih
from trsm.deidentification import deidentify
from trsm.form_parsing import (
    CARE_PLAN_HEADERS,
    HOME_VISIT_HEADERS,
    PSYCHOEDUCATION_HEADERS,
    RISK_QUESTIONS,
    is_identity_label,
    is_printed_label,
    parse_patient_info,
    parse_risk_rows,
    parse_weight_rows,
    split_sections,
)
from trsm.page_types import body_page_codes, excel_page_codes, pdf_key, resolve_page_types
from trsm.form_parsing import normalize_label
from trsm.patient_consolidation import _person_key, build_document_folder_map

CLINICAL_FORMS = ("RH.FR.005", "RH.FR.001")
_DATE_TOKEN = re.compile(r"\d{1,2}[./]\d{1,2}[./]\d{4}")
_INFO_TEXT_FIELDS = (
    "egitim", "medeni_durum", "meslek", "gelir", "barinma", "kimlerle_yasiyor", "oyku", "tani",
)


def _clean(value):
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    text = str(value)
    return text if text.strip() else None


def _mask(value):
    return deidentify(value)["metin"] if value else value


def _mask_pair(sol, sag, report=None):
    """Etiket solda, değer sağdaki hücredeyse değeri tamamen gizler; yoksa hücreleri ayrı maskeler."""
    if sag and is_identity_label(sol):
        if report is not None:
            report["etiket_deger_gizlenen"] += 1
        return _mask(sol), "[GİZLİ]"
    return _mask(sol), _mask(sag)


_RELATIONSHIPS = (
    ("ANNE", "anne"), ("BABA", "baba"), ("EŞ", "eş"), ("KARDEŞ", "kardeş"), ("ÇOCUK", "çocuk"),
    ("OĞL", "oğul"), ("KIZ", "kız"), ("YAKIN", "yakın"), ("KOMŞU", "komşu"),
    ("AKRABA", "akraba"), ("BAKICI", "bakıcı"), ("HEMŞIRE", "hemşire"), ("DOKTOR", "doktor"),
)


def _relationship_only(text):
    """Görüşülen kişi alanından yalnızca yakınlık derecesini bırakır; isim asla saklanmaz."""
    found = []
    for word in normalize_label(text).split():
        for stem, name in _RELATIONSHIPS:
            if word.startswith(stem) and name not in found:
                found.append(name)
    return ", ".join(found) or None


def _date(value):
    return None if pd.isna(value) else parse_tarih(value)


def _section_date(text, fallback):
    match = _DATE_TOKEN.search(text or "")
    return (parse_tarih(match.group(0)) if match else None) or fallback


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
    form_code = document["form_kodu"]
    page_numbers = [p for p, _ in document["pages"]]

    # Tarih belge içinde ileri doldurulur, belge başında sıfırlanır.
    current = None
    first_date = None
    for page_no in page_numbers:
        for row in pages[page_no]:
            current = row["tarih"] or current
            row["dolu_tarih"] = current
            first_date = first_date or row["tarih"]

    belge_id = cur.execute(
        """INSERT INTO belge (hasta_id, form_kodu, kaynak_dosya_adi, ilk_sayfa, son_sayfa, tarih)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (hasta_id, form_code, pdf_name, page_numbers[0], page_numbers[-1], first_date),
    ).fetchone()[0]
    report["belge"] += 1

    document_rows = []
    page_sections = []
    for page_no, source in document["pages"]:
        page_id = cur.execute(
            "INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, %s, %s) RETURNING id",
            (belge_id, page_no, source),
        ).fetchone()[0]
        report["belge_sayfa"] += 1
        rows = pages[page_no]
        cur.executemany(
            """INSERT INTO ham_satir (belge_sayfa_id, sira, tarih, sol_metin, sag_metin)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            [(page_id, i, r["tarih"], r["sol_mask"], r["sag_mask"]) for i, r in enumerate(rows, 1)],
            returning=True,
        )
        ids = []
        while True:
            ids.append(cur.fetchone()[0])
            if not cur.nextset():
                break
        for row, row_id in zip(rows, ids):
            row["ham_id"] = row_id
        report["ham_satir"] += len(rows)
        document_rows.extend(rows)
        page_sections.append((page_no, rows))

    if form_code in CLINICAL_FORMS:
        _load_clinical_notes(cur, report, hasta_id, belge_id, pdf_name, form_code, page_sections)
    if form_code == "RH.FR.001":
        for page_no, rows in page_sections:
            sections = split_sections([(r["sol"], r["sag"]) for r in rows], CARE_PLAN_HEADERS)
            if sections:
                cur.execute(
                    """INSERT INTO bakim_plani_satiri
                       (belge_id, tarih, mevcut_durum, amac_hedef, strateji_mudahale,
                        sorumluluk, sonuc, ayristirilmamis)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (belge_id, rows[0]["dolu_tarih"],
                     *[_mask(sections.get(f)) for f in (
                         "mevcut_durum", "amac_hedef", "strateji_mudahale", "sorumluluk",
                         "sonuc", "ayristirilmamis")]),
                )
                report["bakim_plani_satiri"] += 1
    elif form_code == "RH.FR.002":
        text = " ".join(
            part for r in document_rows for part in (r["sol"], r["sag"]) if part
        )
        info = parse_patient_info(text)
        cur.execute(
            """INSERT INTO hasta_bilgi (belge_id, cinsiyet, dogum_tarihi, egitim, medeni_durum,
                   meslek, gelir, barinma, kimlerle_yasiyor, oyku, tani)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (belge_id, info["cinsiyet"], info["dogum_tarihi"],
             *[_mask(info[f]) for f in _INFO_TEXT_FIELDS]),
        )
        report["hasta_bilgi"] += 1
        # Demografi yalnızca türü başlıktan ya da Excel kodundan KESİN bilinen 002 belgelerinden alınır.
        confirmed = all(source in ("vision_baslik", "excel_kod") for _, source in document["pages"])
        if confirmed and info["dogum_tarihi"]:
            demographics[hasta_id]["dogum"].add(info["dogum_tarihi"])
        if confirmed and info["cinsiyet"]:
            demographics[hasta_id]["cinsiyet"].add(info["cinsiyet"])
    elif form_code == "RH.FR.004":
        for code, answer in parse_risk_rows([(r["sol"], r["sag"]) for r in document_rows]):
            cur.execute(
                "INSERT INTO risk_cevabi (belge_id, soru_id, cevap) VALUES (%s, %s, %s)",
                (belge_id, question_ids[code], answer),
            )
            report["risk_cevabi"] += 1
    elif form_code == "RH.FR.003":
        records = parse_weight_rows(
            [(r["sol"], r["sag"]) for r in document_rows], [r["dolu_tarih"] for r in document_rows]
        )
        for record in records:
            cur.execute(
                "INSERT INTO kilo_olcumu (belge_id, tarih, boy_cm, kilo_kg) VALUES (%s, %s, %s, %s)",
                (belge_id, record["tarih"], record["boy_cm"], record["kilo_kg"]),
            )
            report["kilo_olcumu"] += 1
    elif form_code == "RH.FR.006":
        for page_no, rows in page_sections:
            sections = split_sections([(r["sol"], r["sag"]) for r in rows], HOME_VISIT_HEADERS)
            if sections:
                cur.execute(
                    """INSERT INTO ev_ziyareti
                       (belge_id, tarih, gorusulen_kisi, kapsam, bakim_plani, oneri)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (belge_id, _section_date(sections.get("tarih"), rows[0]["dolu_tarih"]),
                     _relationship_only(sections.get("gorusulen_kisi")),
                     *[_mask(sections.get(f)) for f in ("kapsam", "bakim_plani", "oneri")]),
                )
                report["ev_ziyareti"] += 1
    elif form_code == "RH.FR.010":
        for page_no, rows in page_sections:
            sections = split_sections([(r["sol"], r["sag"]) for r in rows], PSYCHOEDUCATION_HEADERS)
            if sections:
                cur.execute(
                    """INSERT INTO psikoegitim (belge_id, tarih, egitim_konulari, degerlendirme)
                       VALUES (%s, %s, %s, %s)""",
                    (belge_id, rows[0]["dolu_tarih"],
                     _mask(sections.get("egitim_konulari")), _mask(sections.get("degerlendirme"))),
                )
                report["psikoegitim"] += 1


def _load_clinical_notes(cur, report, hasta_id, belge_id, pdf_name, form_code, page_sections):
    """005 ve 001: basılı etiket olmayan her satır bir ziyaret; 005'te ayrıca takip notu."""
    for page_no, rows in page_sections:
        for row in rows:
            if is_printed_label(row["sol"]) and is_printed_label(row["sag"]):
                continue
            cur.execute(
                """INSERT INTO ziyaret
                   (hasta_id, tarih, sayfa_no, kaynak_dosya_adi, ham_mudahale_metni, ham_sonuc_metni)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (hasta_id, row["dolu_tarih"], page_no, pdf_name, row["sol_mask"], row["sag_mask"]),
            )
            report["ziyaret"] += 1
            if form_code == "RH.FR.005":
                cur.execute(
                    """INSERT INTO hasta_takip_notu
                       (belge_id, ham_satir_id, tarih, mudahale, sonuc) VALUES (%s, %s, %s, %s, %s)""",
                    (belge_id, row["ham_id"], row["dolu_tarih"], row["sol_mask"], row["sag_mask"]),
                )
                report["hasta_takip_notu"] += 1
