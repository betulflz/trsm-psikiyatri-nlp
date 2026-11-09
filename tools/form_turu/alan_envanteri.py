"""Her form türü için en az MIN_PDF ayrı PDF'te geçen hücre ifadelerini sayar (basılı etiketler).
Rakamlar silinir. Hasta değerleri eşiğin altında kalır. Yalnızca ifade ve PDF sayısı yazdırılır."""
import csv, re, sys, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
import pandas as pd

MIN_PDF, TOP = 15, 45
excel, tur_csv = sys.argv[1:3]
norm = lambda s: re.sub(r"\.pdf$", "", unicodedata.normalize("NFC", str(s)).strip().lower())

# birlesik_tur.py ile aynı mantık: sayfa türü
df = pd.read_excel(excel); df["d"] = df["Dosya"].map(norm)
metin = (df["Müdahale"].fillna("").astype(str) + " " + df["Sonuç"].fillna("").astype(str)).str.upper()
df["kod"] = metin.str.extract(r"R\s?H\s?[.\-]?\s?F\s?R\s?[.\-]?\s?(\d{3})")[0]
gecerli = {"001","002","003","004","005","006","008","009","010"}
excel_kod = {(d, int(s)): "RH.FR." + g["kod"].value_counts().index[0]
             for (d, s), g in df[df["kod"].isin(gecerli)].groupby(["d", "Sayfa"])}
pdf = defaultdict(dict)
for r in csv.DictReader(open(tur_csv, encoding="utf-8")):
    k = r["kod"]; k = "SINIFLANAMADI" if k in ("RH.FR.905", "RH.FR.000") else k
    pdf[norm(Path(r["yol"]).name)][int(r["sayfa"])] = k
sayfa_tur = {}
for d, sayfalar in pdf.items():
    onceki = None
    for s in sorted(sayfalar):
        v = sayfalar[s]
        t = v if v != "SINIFLANAMADI" else excel_kod.get((d, s)) or onceki
        sayfa_tur[(d, s)] = t
        if t: onceki = t
df["tur"] = [sayfa_tur.get((d, int(s))) for d, s in zip(df["d"], df["Sayfa"])]

def ifade(x):
    x = unicodedata.normalize("NFC", str(x)).upper()
    x = re.sub(r"\d", "", x); x = re.sub(r"[^\wÇĞİÖŞÜ:/ ]", " ", x)
    return re.sub(r"\s+", " ", x).strip()[:70]

print("Satır sayısı tür başına:", df["tur"].value_counts(dropna=False).to_dict())
for tur in ["RH.FR.005", "RH.FR.001", "RH.FR.002", "RH.FR.004", "RH.FR.003", "RH.FR.006", "RH.FR.009", "RH.FR.010"]:
    g = df[df["tur"] == tur]
    for sutun in ["Müdahale", "Sonuç"]:
        say = defaultdict(set)
        for d, v in zip(g["d"], g[sutun]):
            if pd.isna(v): continue
            f = ifade(v)
            if len(f) >= 3: say[f].add(d)
        top = sorted(((len(p), f) for f, p in say.items() if len(p) >= MIN_PDF), reverse=True)[:TOP]
        print(f"\n== {tur} / {sutun} ({len(g)} satır) ==")
        print(" | ".join(f"{f} ({n})" for n, f in top))
