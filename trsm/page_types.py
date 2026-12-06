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

from trsm.form_parsing import (
    CARE_PLAN_HEADERS,
    HOME_VISIT_HEADERS,
    PSYCHOEDUCATION_HEADERS,
    _match_header,
    normalize_label,
    parse_patient_info,
    parse_risk_rows,
)

VALID_CODES = frozenset({
    "RH.FR.001", "RH.FR.002", "RH.FR.003", "RH.FR.004", "RH.FR.005",
    "RH.FR.006", "RH.FR.008", "RH.FR.009", "RH.FR.010", "F-TRSM-07",
})

# Başlığı okunamayan sayfaya "önceki sayfanın türü devam eder" varsayımı yalnızca çok sayfalı
# formlarda güvenilir (başlığı okunmuş çiftlerde devam oranı: 005 %85, 004 %74; 002 %52, 001 %62,
# 003 %4, 006 %1). Diğer türlerde tahmin yerine `belirsiz` bırakılır.
CARRY_TYPES = frozenset({"RH.FR.005", "RH.FR.004"})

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


def _header_hits(cells, headers):
    """Hücrelerin kaç farklı (kimlik dışı) bölüm başlığıyla, `split_sections` ile AYNI kelime-sınırı
    kuralıyla başladığı."""
    normalized = {normalize_label(key): field for key, field in headers.items()}
    found = set()
    for cell in cells:
        matched = _match_header(cell, normalized)
        if matched and matched[0]:
            found.add(matched[0])
    return found


def _page_body_code(rows):
    """Sayfa içeriğinden tek bir türün imzası görünüyorsa o türü, yoksa None döner."""
    cells = [c for row in rows for c in row if c]
    text = " ".join(cells)
    signatures = set()
    if len(parse_risk_rows(rows)) >= 3:  # en az üç farklı basılı soru
        signatures.add("RH.FR.004")
    if len(_header_hits(cells, CARE_PLAN_HEADERS) - {"sonuc"}) >= 2:
        signatures.add("RH.FR.001")
    home = _header_hits(cells, HOME_VISIT_HEADERS)
    if "kapsam" in home and len(home) >= 2:
        signatures.add("RH.FR.006")
    psych = _header_hits(cells, PSYCHOEDUCATION_HEADERS)
    if "egitim_konulari" in psych and "degerlendirme" in psych:
        signatures.add("RH.FR.010")
    info = parse_patient_info(text)
    # Cinsiyet/doğum tarihi tek başına imza değil; en az 3 ETİKETLİ alan gerekir.
    labelled = [f for f in ("egitim", "medeni_durum", "meslek", "gelir", "barinma",
                            "kimlerle_yasiyor", "oyku", "tani") if info[f]]
    if len(labelled) >= 3:
        signatures.add("RH.FR.002")
    # RH.FR.003 (boy/kilo) bilerek yok: sayı aralığı imzası ilaç dozlarını (mg) boy/kilo sanıyordu
    # (381 sayfadan yalnız 6'sı gerçekten 003). Birim arayan sürüm de gerçek sayfaların ~%14'ünü
    # yakaladı. 003 yalnız başlık/Excel kodundan gelir.
    return next(iter(signatures)) if len(signatures) == 1 else None


def body_page_codes(df, only=None):
    """İçeriği tek bir türü gösteren sayfalar: {(pdf_key, sayfa): kod}. `only` verilirse yalnız o sayfalara bakar."""
    pages = defaultdict(list)
    for dosya, sayfa, sol, sag in zip(df["Dosya"], df["Sayfa"], df["Müdahale"], df["Sonuç"]):
        if pd.isna(sayfa):
            continue
        key = (pdf_key(dosya), int(sayfa))
        if only is not None and key not in only:
            continue
        clean = lambda v: None if pd.isna(v) or not str(v).strip() else str(v)
        pages[key].append((clean(sol), clean(sag)))
    codes = {}
    for key, rows in pages.items():
        code = _page_body_code(rows)
        if code:
            codes[key] = code
    return codes


def resolve_page_types(header, excel, body=None, continues=None):
    """{(pdf_key, sayfa): (kod | None, tur_kaynagi)} üretir.

    Öncelik: başlık > Excel kodu > gövde kelimeleri > önceki sayfa (yalnız CARRY_TYPES) > belirsiz.
    `continues(pdf_key, sayfa) -> bool` verilirse önceki sayfanın türü yalnız o "evet" derse taşınır.
    """
    body = body or {}
    pages_by_pdf = defaultdict(set)
    for key, page in list(header) + list(excel) + list(body):
        pages_by_pdf[key].add(page)
    result = {}
    for key, pages in pages_by_pdf.items():
        previous = None
        for page in sorted(pages):
            if header.get((key, page)):
                resolved = (header[(key, page)], "vision_baslik")
            elif excel.get((key, page)):
                resolved = (excel[(key, page)], "excel_kod")
            elif body.get((key, page)):
                resolved = (body[(key, page)], "govde_kelime")
            elif previous in CARRY_TYPES and (continues is None or continues(key, page)):
                resolved = (previous, "onceki_sayfa")
            else:
                resolved = (None, "belirsiz")
            result[(key, page)] = resolved
            if resolved[0]:
                previous = resolved[0]
            elif continues is not None:
                # Kapı sayfayı yalnız bitişik önceki sayfayla karşılaştırır; türü bilinmeyen bir
                # sayfanın ötesinden tür taşınırsa kapı ile taşınan tür farklı sayfalara bakar.
                previous = None
    return result
