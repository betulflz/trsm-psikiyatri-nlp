"""Bir belgeyi (belge → sayfa → ham satır → tür tabloları) yazar.

Excel yükleyici ve mobil rapor kaydı aynı yazımı kullanır. Tür koduna göre ayrıştırma
yapılır; tanınmayan kod (örn. 'DIGER' ya da None) yalnızca belge/sayfa/ham satır yazar.
"""
import re

from trsm.cleaning import parse_tarih
from trsm.deidentification import deidentify
from trsm.form_parsing import (
    CARE_PLAN_HEADERS,
    HOME_VISIT_HEADERS,
    PSYCHOEDUCATION_HEADERS,
    RISK_QUESTIONS,
    is_identity_label,
    is_printed_label,
    normalize_label,
    parse_patient_info,
    parse_risk_rows,
    parse_weight_rows,
    split_sections,
)

CLINICAL_FORMS = ("RH.FR.005", "RH.FR.001")
_DATE_TOKEN = re.compile(r"\d{1,2}[./]\d{1,2}[./]\d{4}")
_INFO_TEXT_FIELDS = (
    "egitim", "medeni_durum", "meslek", "gelir", "barinma", "kimlerle_yasiyor", "oyku", "tani",
)
# `belge_fields` yalnızca bu sütunları kabul eder; anahtarlar SQL'e yazıldığı için beyaz liste şart.
_BELGE_EXTRA_COLUMNS = (
    "kaynak", "kaydeden_kullanici_id", "kayit_zamani", "onerilen_form_kodu",
    "tur_belirleme", "istek_kimligi", "gonderen_kullanici_id",
)


def risk_question_ids(cur):
    """Risk sorularını (yoksa) yazar ve ``{kod: id}`` döner; Excel ve mobil kayıt ortak kullanır."""
    cur.executemany(
        "INSERT INTO risk_sorusu (kod, bolum, metin) VALUES (%s, %s, %s) ON CONFLICT (kod) DO NOTHING",
        [(code, section, text) for code, (section, text) in RISK_QUESTIONS.items()],
    )
    return dict(cur.execute("SELECT kod, id FROM risk_sorusu").fetchall())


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


def _section_date(text, fallback):
    match = _DATE_TOKEN.search(text or "")
    return (parse_tarih(match.group(0)) if match else None) or fallback


def write_document(
    cur, report, *, hasta_id, form_code, source_name, pages, question_ids,
    belge_fields=None, demographics=None,
):
    """`pages` = [(sayfa_no, tur_kaynagi, satırlar)]; satır = sol/sag/sol_mask/sag_mask/tarih
    (+ isteğe bağlı dolu_tarih, yoksa tarih kullanılır). `belge_id` döner.

    `demographics` verilirse 002 belgesinden doğum/cinsiyet toplanır (Excel); None ise toplanmaz.
    """
    extra = dict(belge_fields or {})
    unknown = set(extra) - set(_BELGE_EXTRA_COLUMNS)
    if unknown:
        raise ValueError(f"belge_fields içinde izin verilmeyen sütun: {sorted(unknown)}")

    if extra.get("istek_kimligi") is not None and extra.get("kaydeden_kullanici_id") is None:
        raise ValueError("istek_kimligi, kaydeden_kullanici_id olmadan yazılamaz")

    # Çağıranın satır sözlükleri değişmesin diye kopya alınır.
    pages = [(no, source, [dict(r) for r in rows]) for no, source, rows in pages]
    for _, _, rows in pages:
        for row in rows:
            row["dolu_tarih"] = row["dolu_tarih"] if row.get("dolu_tarih") else row["tarih"]
    page_numbers = [no for no, _, _ in pages]
    first_date = next((r["tarih"] for _, _, rows in pages for r in rows if r["tarih"]), None)

    columns = ["hasta_id", "form_kodu", "kaynak_dosya_adi", "ilk_sayfa", "son_sayfa", "tarih", *extra]
    values = [hasta_id, form_code, source_name, page_numbers[0], page_numbers[-1], first_date,
              *extra.values()]
    belge_id = cur.execute(
        f"INSERT INTO belge ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))}) RETURNING id",
        values,
    ).fetchone()[0]
    report["belge"] += 1

    document_rows = []
    page_sections = []
    for page_no, source, rows in pages:
        page_id = cur.execute(
            "INSERT INTO belge_sayfa (belge_id, sayfa_no, tur_kaynagi) VALUES (%s, %s, %s) RETURNING id",
            (belge_id, page_no, source),
        ).fetchone()[0]
        report["belge_sayfa"] += 1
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
        _load_clinical_notes(cur, report, hasta_id, belge_id, source_name, form_code, page_sections)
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
        if demographics is not None:
            # Demografi yalnızca türü başlıktan ya da Excel kodundan KESİN bilinen 002 belgelerinden alınır.
            confirmed = all(source in ("vision_baslik", "excel_kod") for _, source, _ in pages)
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
    return belge_id


def _load_clinical_notes(cur, report, hasta_id, belge_id, source_name, form_code, page_sections):
    """005 ve 001: basılı etiket olmayan her satır bir ziyaret; 005'te ayrıca takip notu."""
    for page_no, rows in page_sections:
        for row in rows:
            if is_printed_label(row["sol"]) and is_printed_label(row["sag"]):
                continue
            cur.execute(
                """INSERT INTO ziyaret
                   (hasta_id, belge_id, tarih, sayfa_no, kaynak_dosya_adi, ham_mudahale_metni, ham_sonuc_metni)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (hasta_id, belge_id, row["dolu_tarih"], page_no, source_name,
                 row["sol_mask"], row["sag_mask"]),
            )
            report["ziyaret"] += 1
            if form_code == "RH.FR.005":
                cur.execute(
                    """INSERT INTO hasta_takip_notu
                       (belge_id, ham_satir_id, tarih, mudahale, sonuc) VALUES (%s, %s, %s, %s, %s)""",
                    (belge_id, row["ham_id"], row["dolu_tarih"], row["sol_mask"], row["sag_mask"]),
                )
                report["hasta_takip_notu"] += 1
