"""Gerçek arşiv PDF'lerini otomatik maskeli sayfa resimlerine çevirir (toplu OCR için).

Maskeleme Mac'in yerel yazı tanıması (Apple Vision) ile yapılır, hiçbir veri dışarı gitmez:
  1) "Adı/Soyadı/T.C./Kimlik/Hasta adı" etiketli satır, okuma yönünde sayfa kenarına kadar kapatılır,
  2) 11 haneli sayı içeren satır kapatılır,
  3) hasta klasörü / PDF adındaki isim parçalarına benzeyen kelime içeren satır kapatılır.
İlk sayfada hiçbiri bulunamazsa sayfa "supheli" sayılır ve OCR'a gönderilmez.

GİZLİLİK: Çıktılar repo dışında ~/trsm_toplu_ocr/ altında kalır. Ekrana yalnız sayı yazılır.

  uv run --with pypdfium2 --with pyobjc-framework-Vision --with pyobjc-framework-Quartz \
      python spikes/modal_ocr/toplu_hazirla.py hazirla
  ... toplu_hazirla.py onizle      # rastgele maskeli sayfaları tarayıcıda açar (yalnız yerel)
"""
import argparse
import difflib
import hashlib
import html
import io
import json
import random
import re
import subprocess
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pypdfium2 as pdfium
from PIL import ImageDraw

KOKLER = [Path.home() / "TRSM-devamı", Path.home() / "TRSM:MUGLA", Path.home() / "TRSM-MUGLA"]
CIKIS = Path.home() / "trsm_toplu_ocr"
UZUN_KENAR = 1280
PAY = 0.012  # kutulara eklenen pay (sayfa oranı)

ETIKET = re.compile(r"(?<!\w)(ad[ıi]?|soyad[ıi]?|isim|ismi|t\.?\s*c\.?|tckn|kimlik)(?!\w)")
TC = re.compile(r"(?<!\d)\d(?:\s?\d){10}(?!\d)")
DURAK = {"rapor", "epikriz", "dosya", "form", "sayfa", "tarama", "scan", "hasta", "yeni", "eski",
         "kopya", "pdf", "son", "ilk", "devam", "mugla", "trsm", "dosyasi", "belge", "ekler"}


def norm(s):
    s = unicodedata.normalize("NFC", s).replace("İ", "i").replace("I", "ı").lower()
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def isim_parcalari(pdf_yolu):
    kaynak = f"{pdf_yolu.parent.name} {pdf_yolu.stem}"
    return {p for p in re.findall(r"[^\W\d_]+", norm(kaynak)) if len(p) >= 3 and p not in DURAK}


def pdfler():
    return sorted(p for k in KOKLER if k.is_dir() for p in k.rglob("*.pdf") if p.is_file())


def render(belge, sayfa_no):
    sayfa = belge[sayfa_no]
    w, h = sayfa.get_size()
    return sayfa.render(scale=UZUN_KENAR / max(w, h)).to_pil().convert("RGB")


def satirlar(resim):
    """Apple Vision: [(metin, x0, y0, x1, y1)] — oranlar, sol üst köşe başlangıç."""
    import Quartz
    import Vision
    from Foundation import NSData

    tampon = io.BytesIO()
    resim.save(tampon, format="JPEG", quality=90)
    veri = NSData.dataWithBytes_length_(tampon.getvalue(), len(tampon.getvalue()))
    kaynak = Quartz.CGImageSourceCreateWithData(veri, None)
    cg = Quartz.CGImageSourceCreateImageAtIndex(kaynak, 0, None)
    istek = Vision.VNRecognizeTextRequest.alloc().init()
    istek.setRecognitionLevel_(0)
    istek.setRecognitionLanguages_(["tr-TR"])
    istek.setUsesLanguageCorrection_(False)
    Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None).performRequests_error_([istek], None)
    sonuc = []
    for g in istek.results() or []:
        b = g.boundingBox()
        x0, y0 = b.origin.x, 1 - b.origin.y - b.size.height
        sonuc.append((g.topCandidates_(1)[0].string(), x0, y0, x0 + b.size.width, y0 + b.size.height))
    return sonuc


def maske_kutulari(resim, parcalar):
    kutular, nedenler = [], set()
    for metin, x0, y0, x1, y1 in satirlar(resim):
        n = norm(metin)
        kutu = (x0 - PAY, y0 - PAY, x1 + PAY, y1 + PAY)
        if ETIKET.search(n):
            nedenler.add("etiket")
            # Okuma yönünde (uzun kenar) sayfa kenarına kadar uzat: etiketin yanındaki değer de kapansın.
            if (x1 - x0) * resim.width >= (y1 - y0) * resim.height:
                kutu = (x0 - PAY, y0 - PAY, 1, y1 + PAY)
            else:
                kutu = (x0 - PAY, 0, x1 + PAY, 1)
            kutular.append(kutu)
            continue
        if TC.search(metin):
            nedenler.add("tc")
            kutular.append(kutu)
            continue
        kelimeler = re.findall(r"[^\W\d_]+", n)
        if any(len(k) >= 3 and difflib.get_close_matches(k, parcalar, n=1, cutoff=0.8) for k in kelimeler):
            nedenler.add("isim")
            kutular.append(kutu)
    return kutular, nedenler


def boya(resim, kutular):
    ciz = ImageDraw.Draw(resim)
    W, H = resim.size
    for x0, y0, x1, y1 in kutular:
        ciz.rectangle((max(0, x0) * W, max(0, y0) * H, min(1, x1) * W, min(1, y1) * H), fill=(0, 0, 0))
    return resim


def _hazirla_pdf(yol):
    klasor = CIKIS / "sayfalar"
    supheli_klasor = CIKIS / "supheli"
    kimlik = hashlib.sha1(str(yol).encode()).hexdigest()[:12]
    parcalar = isim_parcalari(yol)
    kayitlar = []
    belge = pdfium.PdfDocument(yol)
    try:
        for s in range(len(belge)):
            ad = f"{kimlik}_{s + 1:03d}.jpg"
            kayit = {"id": ad[:-4], "pdf": str(yol), "sayfa": s + 1}
            if (klasor / ad).exists() or (supheli_klasor / ad).exists():
                kayit["durum"] = "onceden"
                kayitlar.append(kayit)
                continue
            resim = render(belge, s)
            kutular, nedenler = maske_kutulari(resim, parcalar)
            boya(resim, kutular)
            supheli = s == 0 and not nedenler
            hedef = (supheli_klasor if supheli else klasor) / ad
            gecici = hedef.with_suffix(".tmp.jpg")
            resim.save(gecici, quality=88)
            gecici.rename(hedef)
            kayit.update(durum="supheli" if supheli else "hazir", kutu=len(kutular), neden=sorted(nedenler))
            kayitlar.append(kayit)
    finally:
        belge.close()
    return kayitlar


def hazirla(args):
    (CIKIS / "sayfalar").mkdir(parents=True, exist_ok=True)
    (CIKIS / "supheli").mkdir(parents=True, exist_ok=True)
    liste = pdfler()
    if args.sinir:
        liste = liste[: args.sinir]
    kayitlar = []
    with ProcessPoolExecutor(max_workers=args.isci) as havuz:
        for i, k in enumerate(havuz.map(_hazirla_pdf, liste, chunksize=2), 1):
            kayitlar.extend(k)
            if i % 25 == 0 or i == len(liste):
                print(f"{i}/{len(liste)} PDF, {len(kayitlar)} sayfa", flush=True)
    with open(CIKIS / "sayfa_listesi.jsonl", "w", encoding="utf-8") as f:  # hasta yolu içerir, yerelde kalır
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    ilk = [k for k in kayitlar if k["sayfa"] == 1 and k["durum"] != "onceden"]
    say = lambda kosul: sum(1 for k in kayitlar if kosul(k))
    print(json.dumps({
        "sayfa": len(kayitlar),
        "hazir": say(lambda k: k["durum"] == "hazir"),
        "supheli_gonderilmeyecek": say(lambda k: k["durum"] == "supheli"),
        "maske_konan_sayfa": say(lambda k: k.get("kutu", 0) > 0),
        "ilk_sayfa": len(ilk),
        "ilk_sayfada_etiket": sum("etiket" in k["neden"] for k in ilk),
        "ilk_sayfada_isim": sum("isim" in k["neden"] for k in ilk),
        "ilk_sayfada_tc": sum("tc" in k["neden"] for k in ilk),
    }, indent=2))


def onizle(args):
    klasor = CIKIS / "onizleme"
    klasor.mkdir(parents=True, exist_ok=True)
    for eski in klasor.glob("*.jpg"):
        eski.unlink()
    rnd = random.Random(args.tohum)
    ilkler = sorted((CIKIS / "sayfalar").glob("*_001.jpg"))
    digerleri = [p for p in (CIKIS / "sayfalar").glob("*.jpg") if not p.name.endswith("_001.jpg")]
    supheliler = sorted((CIKIS / "supheli").glob("*.jpg"))
    secim = ([("ilk sayfa", p) for p in rnd.sample(ilkler, min(args.adet, len(ilkler)))]
             + [("iç sayfa", p) for p in rnd.sample(digerleri, min(args.adet // 2, len(digerleri)))]
             + [("ŞÜPHELİ – gönderilmeyecek", p) for p in rnd.sample(supheliler, min(6, len(supheliler)))])
    kartlar = []
    for i, (etiket, p) in enumerate(secim):
        ad = f"{i:03d}.jpg"
        (klasor / ad).write_bytes(p.read_bytes())
        kartlar.append(f'<figure><img src="{ad}"><figcaption>{i + 1}. {html.escape(etiket)}</figcaption></figure>')
    (klasor / "index.html").write_text(f"""<!doctype html><meta charset="utf-8"><title>Maske kontrol</title>
<style>body{{font-family:sans-serif;margin:16px}} .g{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}}
img{{width:100%;border:1px solid #ccc}} figcaption{{font-weight:bold}}</style>
<h2>Modal'a gidecek hâliyle sayfalar – açıkta ad/soyad/TC kalan var mı?</h2>
<div class="g">{''.join(kartlar)}</div>""", "utf-8")
    subprocess.run(["open", str(klasor / "index.html")])
    print(f"önizleme: {len(secim)} sayfa")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mod", choices=["onizle", "hazirla"])
    ap.add_argument("--sinir", type=int, default=0, help="yalnız ilk N PDF (deneme)")
    ap.add_argument("--isci", type=int, default=8)
    ap.add_argument("--adet", type=int, default=18)
    ap.add_argument("--tohum", type=int, default=1)
    args = ap.parse_args()
    onizle(args) if args.mod == "onizle" else hazirla(args)
