"""Vision başlık türü + Excel metnindeki kod + komşu sayfa ile sayfa türünü kesinleştirir. Yalnızca sayı yazar."""
import csv, re, sys, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
import pandas as pd

excel, tur_csv = sys.argv[1:3]
norm = lambda s: re.sub(r"\.pdf$", "", unicodedata.normalize("NFC", str(s)).strip().lower())
df = pd.read_excel(excel)
df["d"] = df["Dosya"].map(norm)
metin = (df["Müdahale"].fillna("").astype(str) + " " + df["Sonuç"].fillna("").astype(str)).str.upper()
df["kod"] = metin.str.extract(r"R\s?H\s?[.\-]?\s?F\s?R\s?[.\-]?\s?(\d{3})")[0]
gecerli = {"001","002","003","004","005","006","008","009","010"}
excel_kod = {}
for (d, s), g in df[df["kod"].isin(gecerli)].groupby(["d", "Sayfa"]):
    excel_kod[(d, int(s))] = "RH.FR." + g["kod"].value_counts().index[0]

pdf = defaultdict(dict)
for r in csv.DictReader(open(tur_csv, encoding="utf-8")):
    k = r["kod"]
    if k in ("RH.FR.905", "RH.FR.000"): k = "SINIFLANAMADI"
    pdf[norm(Path(r["yol"]).name)][int(r["sayfa"])] = k

kaynak = Counter(); son = Counter(); celiski = 0
for d, sayfalar in pdf.items():
    onceki = None
    for s in sorted(sayfalar):
        v = sayfalar[s]; e = excel_kod.get((d, s))
        if v != "SINIFLANAMADI":
            kaynak["vision başlık"] += 1
            if e and e != v: celiski += 1
            t = v
        elif e:
            kaynak["excel metnindeki kod"] += 1; t = e
        elif onceki:
            kaynak["önceki sayfadan devam"] += 1; t = onceki
        else:
            kaynak["hâlâ belirsiz"] += 1; t = None
        if t: son[t] += 1; onceki = t
        else: son["BELİRSİZ"] += 1
print("Tür kaynağı:", kaynak.most_common())
print("Vision ile Excel kodunun çeliştiği sayfa:", celiski)
print("Son dağılım:", son.most_common())
