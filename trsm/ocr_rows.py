"""OCR düz metnini `write_document`'ın beklediği satır sözlüklerine çevirir ve form türü önerir.

Saf modül: veritabanı yok. Girdi metin, mobilde kimliksizleştirilmiş OCR çıktısıdır.
"""
import re
from datetime import date

from trsm.document_writer import CLINICAL_FORMS
from trsm.page_types import _CODE_PATTERN, VALID_CODES, _page_body_code

_ANSWERS = frozenset({"evet", "hayır", "hayir", "☑", "☐", "✓"})
_MARKS = "☑☐✓"
_EARLIEST = date(1970, 1, 1)
_DATE_AT_START = re.compile(r"^\s*(\d{1,2})[./\-](\d{1,2})[./\-](\d{2,4})\b")
_DATE_ANYWHERE = re.compile(r"(?<!\d)(\d{1,2})[./\-](\d{1,2})[./\-](\d{2,4})(?!\d)")


def _iso_date(day, month, year, report_date=""):
    """GG, AA, YY(YY) -> 'YYYY-AA-GG'; geçersiz ya da [1970-01-01, rapor_tarihi] dışında None.

    Yıl ham metin olarak 2 ya da 4 haneli olmalı. İki haneli yıl kuralı: 00-69 -> 20xx,
    70-99 -> 19xx (geçmiş kayıtlar 1970'ten sonrasıdır).
    """
    if len(year) not in (2, 4):
        return None
    year = int(year) if len(year) == 4 else (
        2000 + int(year) if int(year) < 70 else 1900 + int(year))
    try:
        found = date(year, int(month), int(day))
        latest = date.fromisoformat(report_date) if report_date else None
    except ValueError:
        return None
    if found < _EARLIEST or (latest and found > latest):
        return None
    return found.isoformat()


def _leading_date(line, report_date):
    """(iso_tarih, tarihsiz_kalan) ya da (None, line); yalnız geçerli tarih sayılır."""
    match = _DATE_AT_START.match(line)
    if match:
        iso = _iso_date(*match.groups(), report_date)
        if iso:
            return iso, line[match.end():].strip(" \t:-–")
    return None, line


def _any_date(line, report_date):
    for match in _DATE_ANYWHERE.finditer(line):
        iso = _iso_date(*match.groups(), report_date)
        if iso:
            return iso
    return None


def _fold(token):
    """Türkçe harf katlama: İ->i, I->ı, sonra küçük harf."""
    return token.replace("İ", "i").replace("I", "ı").lower()


def _lines(text):
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def _split_answer(line):
    """Doğrusal: sondaki noktalamayı at, son sözcük cevap kümesindeyse sağ hücreye ayır."""
    text = line.rstrip(" \t.,;:")
    if text and text[-1] in _MARKS:
        sol = text[:-1].rstrip()
        return (sol, text[-1]) if sol else (line, "")
    parts = text.rsplit(maxsplit=1)
    if len(parts) == 2 and _fold(parts[1]) in _ANSWERS:
        return parts[0].rstrip(), parts[1]
    return line, ""


def _clinical_rows(lines, report_date):
    rows = []
    current = None
    for line in lines:
        iso, rest = _leading_date(line, report_date)
        if iso:
            current = {"sol": [rest] if rest else [], "sag": "", "tarih": iso}
            rows.append(current)
        else:
            if current is None:  # ilk tarihten (ya da tarihsiz sayfada baştan) önceki satırlar
                current = {"sol": [], "sag": "", "tarih": report_date}
                rows.append(current)
            current["sol"].append(line)
    return [
        {"sol": "\n".join(r["sol"]), "sag": r["sag"], "tarih": r["tarih"]}
        for r in rows if r["sol"]
    ]


def page_rows(text, form_code, report_date):
    """Sayfa metnini [{'sol','sag','tarih'}] satırlarına çevirir (`*_mask` alanlarını çağıran doldurur)."""
    lines = _lines(text)
    if form_code in CLINICAL_FORMS:
        return _clinical_rows(lines, report_date)
    rows = []
    for line in lines:
        sol, sag = _split_answer(line)
        rows.append({"sol": sol, "sag": sag, "tarih": _any_date(line, report_date)})
    return rows


def suggest_form_code(pages):
    """Sayfa metinlerinden form türü önerir: ilk sayfada kod, sonra herhangi sayfada kod, sonra gövde."""
    ordered = list(pages)
    for candidate in ordered:  # ilk sayfa önce, sonra diğerleri
        for match in _CODE_PATTERN.finditer((candidate or "").upper()):
            code = f"RH.FR.{match.group(1)}"
            if code in VALID_CODES:
                return {"form_kodu": code, "kaynak": "ocr_kod"}
    for candidate in ordered:
        rows = [(r["sol"], r["sag"]) for r in page_rows(candidate, None, "")]
        code = _page_body_code(rows)
        if code:
            return {"form_kodu": code, "kaynak": "govde_kelime"}
    return {"form_kodu": "DIGER", "kaynak": "bulunamadi"}
