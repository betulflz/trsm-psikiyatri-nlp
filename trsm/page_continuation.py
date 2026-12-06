"""Başlığı okunamayan sayfanın, önceki sayfanın formunun devamı olup olmadığına karar verir.

Karar sayfa şeklinden (satır sayısı, boş hücre oranı, hücre uzunluğu, tarih/sayı/doz/işaret
oranları ve önceki sayfayla farkları) verilir. Model her kurulumda, aynı Excel'de türü başlık ya da
Excel koduyla BİLİNEN ardışık sayfa çiftlerinden eğitilir; kaydedilmiş model dosyası yoktur.
Yeterli veri yoksa hiç tahmin yapılmaz (sayfa `belirsiz` kalır).

Ölçüm (türü bilinen ~2800 çift, PDF bazlı çapraz doğrulama): eşik 0,8'de çiftlerin %77'si kabul
edilir ve kabul edilenlerin %98'i gerçekten aynı türdür ("her zaman devam" kuralı: %82).
"""
import re
from collections import defaultdict

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier

from trsm.page_types import CARRY_TYPES, pdf_key

CONTINUATION_THRESHOLD = 0.8
MIN_PAIRS = 200
MIN_PER_CLASS = 20

_DATE = re.compile(r"\d{1,2}[./]\d{1,2}[./]\d{2,4}")
_DIGIT = re.compile(r"\d")
_DOSE = re.compile(r"\bmg\b", re.I)
_MARK = re.compile(r"[☑☐✓✔]|\bEVET\b|\bHAYIR\b")


def _clean(value):
    return "" if pd.isna(value) else str(value).strip()


def _page_rows(df):
    pages = defaultdict(list)
    for dosya, sayfa, sol, sag in zip(df["Dosya"], df["Sayfa"], df["Müdahale"], df["Sonuç"]):
        if pd.isna(sayfa):
            continue
        pages[(pdf_key(dosya), int(sayfa))].append((_clean(sol), _clean(sag)))
    return pages


def _features(rows):
    left = [r[0] for r in rows]
    right = [r[1] for r in rows]
    joined = [a + " " + b for a, b in rows]
    cells = [c for c in left + right if c] or [""]
    letters = [c for c in cells if any(ch.isalpha() for ch in c)]
    return np.array([
        np.log1p(len(rows)),
        np.mean([not c for c in left]),
        np.mean([not c for c in right]),
        np.log1p(np.mean([len(c) for c in left])),
        np.log1p(np.mean([len(c) for c in right])),
        np.mean([bool(_DATE.search(t)) for t in joined]),
        np.mean([bool(_DIGIT.search(t)) for t in joined]),
        np.mean([bool(_DOSE.search(t)) for t in joined]),
        np.mean([bool(_MARK.search(t)) for t in joined]),
        np.mean([c.isupper() for c in letters]) if letters else 0.0,
    ])


def _pair_vector(previous_rows, rows):
    current, before = _features(rows), _features(previous_rows)
    return np.concatenate([current, np.abs(current - before)])


def build_continuation_rule(df, known):
    """`rule(pdf_key, sayfa) -> bool` üretir.

    `known`: {(pdf_key, sayfa): kod} yalnızca başlık/Excel kodundan gelen kesin türler.
    """
    pages = _page_rows(df)
    by_pdf = defaultdict(list)
    for key, page in pages:
        by_pdf[key].append(page)
    previous_page = {}
    for key, numbers in by_pdf.items():
        ordered = sorted(numbers)
        for before, page in zip(ordered, ordered[1:]):
            previous_page[(key, page)] = before

    vectors, labels = [], []
    for (key, page), before in previous_page.items():
        previous_type, current_type = known.get((key, before)), known.get((key, page))
        if previous_type in CARRY_TYPES and current_type:
            vectors.append(_pair_vector(pages[(key, before)], pages[(key, page)]))
            labels.append(int(current_type == previous_type))

    positives = sum(labels)
    if len(labels) < MIN_PAIRS or min(positives, len(labels) - positives) < MIN_PER_CLASS:
        return lambda key, page: False

    model = GradientBoostingClassifier(random_state=0, n_estimators=150, max_depth=3)
    model.fit(np.array(vectors), np.array(labels))

    def rule(key, page):
        before = previous_page.get((key, page))
        if before is None:
            return False
        vector = _pair_vector(pages[(key, before)], pages[(key, page)])
        return bool(model.predict_proba([vector])[0, 1] >= CONTINUATION_THRESHOLD)

    return rule
