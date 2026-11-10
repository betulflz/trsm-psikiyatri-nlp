"""Her PDF sayfasının form türünü (RH.FR.xxx) belirler.

Öncelik: Vision başlık kodu > Excel metnindeki kod > aynı PDF'te önceki sayfanın
türü > belirsiz. Tür kaynağı her sayfa için döndürülür.
"""
import csv
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

VALID_CODES = frozenset({
    "RH.FR.001", "RH.FR.002", "RH.FR.003", "RH.FR.004", "RH.FR.005",
    "RH.FR.006", "RH.FR.008", "RH.FR.009", "RH.FR.010", "F-TRSM-07",
})

_CODE_PATTERN = re.compile(r"R\s?H\s?[.\-]?\s?F\s?R\s?[.\-]?\s?(\d{3})")


def pdf_key(name):
    """Excel `Dosya` değeri ile PDF dosya adını aynı anahtara indirir."""
    text = unicodedata.normalize("NFC", str(name)).strip()
    text = re.sub(r"\s+", " ", text).casefold()
    return re.sub(r"\s*\.pdf$", "", text)


def load_header_codes(csv_path):
    """Başlık aracı CSV'sini (`kod,yol,sayfa`) {(pdf_key, sayfa): kod | None} yapar."""
    codes = {}
    with open(csv_path, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            code = row["kod"].strip()
            codes[(pdf_key(Path(row["yol"]).name), int(row["sayfa"]))] = (
                code if code in VALID_CODES else None
            )
    return codes


def excel_page_codes(df):
    """Excel metninde geçen en sık geçerli form kodunu sayfa başına döndürür."""
    text = (
        df["Müdahale"].fillna("").astype(str) + " " + df["Sonuç"].fillna("").astype(str)
    ).str.upper()
    found = text.str.extract(_CODE_PATTERN)[0]
    counts = defaultdict(Counter)
    for dosya, sayfa, digits in zip(df["Dosya"], df["Sayfa"], found):
        if pd.isna(sayfa):
            continue  # sayfa numarasız satır bir sayfaya anahtarlanamaz
        if isinstance(digits, str) and f"RH.FR.{digits}" in VALID_CODES:
            counts[(pdf_key(dosya), int(sayfa))][f"RH.FR.{digits}"] += 1
    return {page: counter.most_common(1)[0][0] for page, counter in counts.items()}


def resolve_page_types(header, excel):
    """{(pdf_key, sayfa): (kod | None, tur_kaynagi)} üretir."""
    pages_by_pdf = defaultdict(set)
    for key, page in list(header) + list(excel):
        pages_by_pdf[key].add(page)
    result = {}
    for key, pages in pages_by_pdf.items():
        previous = None
        for page in sorted(pages):
            if header.get((key, page)):
                resolved = (header[(key, page)], "vision_baslik")
            elif excel.get((key, page)):
                resolved = (excel[(key, page)], "excel_kod")
            elif previous:
                resolved = (previous, "onceki_sayfa")
            else:
                resolved = (None, "belirsiz")
            result[(key, page)] = resolved
            if resolved[0]:
                previous = resolved[0]
    return result
