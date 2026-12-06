"""Yan çevrilmiş (90°/270°) sayfa fotoğraflarını OCR'dan önce döndürür.

Neden: yan duran sayfalar daha kötü okunuyor (elle düzeltilmiş 125 test sayfasında 9B medyan hata %64,
diğerleri %42).

Karar (yalnız yerel, hiçbir veri dışarı gitmez):
  1. Yan mı? Apple Vision metin satırı kutuları: uzun (8+ karakter) satırların en az %50'si dikse (yükseklik >
     genişlik) sayfa yandır. Dik sayfalarda bu oran ~0, yan sayfalarda ~1 (125 sayfada net ayrıldı).
  2. Hangi yöne? Sayfa 90° ve 270° döndürülür; formların sabit başlık/sütun kelimelerini (TOPLUM, MERKEZ,
     FORMU, REVİZYON, TARİH...) Tesseract'ın daha çok bulduğu yön seçilir (fark en az 2, yoksa 'yönü belirsiz',
     döndürülmez). 125 test sayfasında 16'sının yönü bulundu ve kontak sayfasında hepsi dik çıktı.
  Denenip bırakılanlar: Tesseract OSD (yan sayfalarda yönde yarı yarıya 180° yanılıyor, bazı sayfalarda hiç sonuç
  yok), Tesseract kelime güveni (el yazılı formlarda ayırt edemiyor), Vision karakter sayısı (Vision yönden
  bağımsız okuyor), Vision QR bulucu (fotoğraflarda hiç QR bulamadı).

Varsayılan KURU ÇALIŞMA (resimlere dokunmaz, yalnız rapor yazar). --uygula ile:
  - orijinal ~/trsm_toplu_ocr/sayfalar_yonsuz/ içine yedeklenir, sonra resim yerinde döndürülür;
  - ~/trsm_toplu_ocr/yon_duzeltilen.csv'ye (id, R) yazılır (R: PIL rotate açısı, saat yönünün tersi).
Daha önce döndürülen sayfa tekrar döndürülmez (günlükte olanlar atlanır).

GİZLİLİK: Ekrana ve rapora yalnız rastgele sayfa kimliği ve sayılar yazılır.

  uv run --with pyobjc-framework-Vision --with pyobjc-framework-Quartz \\
      python spikes/modal_ocr/yon_duzelt.py [--klasor KLASOR] [--uygula] [--rapor DOSYA]
"""
import argparse
import csv
import io
import multiprocessing
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image

KOK = Path.home() / "trsm_toplu_ocr"
ESIK_DIK = 0.5
ESIK_FARK = 2
ANAHTAR = ("TOPLUM", "MERKEZ", "FORMU", "KONTROL", "KOPYA", "DOKUMAN", "DOKÜMAN", "REVIZYON", "REVİZYON",
           "YAYIN", "TARIH", "TARİH", "MUDAHALE", "MÜDAHALE", "SONUC", "SONUÇ", "HASTA", "BAKIM", "PLANI", "TAKIP",
           "TAKİP", "DEGERLENDIRME", "DEĞERLENDİRME")


def dikey_oran(resim):
    """Uzun (8+ karakter) Vision satırlarının kaçı dik (yükseklik > genişlik). Satır yoksa None."""
    import Quartz
    import Vision
    from Foundation import NSData

    kopya = resim.copy()
    kopya.thumbnail((1280, 1280))
    tampon = io.BytesIO()
    kopya.save(tampon, format="JPEG", quality=85)
    veri = NSData.dataWithBytes_length_(tampon.getvalue(), len(tampon.getvalue()))
    kaynak = Quartz.CGImageSourceCreateWithData(veri, None)
    cg = Quartz.CGImageSourceCreateImageAtIndex(kaynak, 0, None)
    istek = Vision.VNRecognizeTextRequest.alloc().init()
    istek.setRecognitionLevel_(0)
    istek.setRecognitionLanguages_(["tr-TR"])
    istek.setUsesLanguageCorrection_(False)
    Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None).performRequests_error_([istek], None)
    w, h = kopya.size
    uzun = [g for g in (istek.results() or []) if len(g.topCandidates_(1)[0].string()) >= 8]
    if len(uzun) < 3:
        return None
    dik = sum(1 for g in uzun if g.boundingBox().size.height * h > g.boundingBox().size.width * w)
    return dik / len(uzun)


def anahtar_sayisi(resim):
    """Formların sabit başlık/sütun kelimelerinden kaçı (farklı) Tesseract'la bulundu. Dik sayfada yüksek."""
    with tempfile.NamedTemporaryFile(suffix=".jpg") as t:
        resim.save(t.name, format="JPEG", quality=85)
        p = subprocess.run(["tesseract", t.name, "stdout", "--psm", "11", "-l", "eng"], capture_output=True, text=True)
    metin = p.stdout.upper()
    return sum(1 for k in ANAHTAR if k in metin)


def yon_sec(im):
    """Yan sayfa için 90 ya da 270 (fark ESIK_FARK'tan azsa 0 = belirsiz)."""
    kucuk = im.copy()
    kucuk.thumbnail((1600, 1600))
    k90 = anahtar_sayisi(kucuk.rotate(90, expand=True))
    k270 = anahtar_sayisi(kucuk.rotate(270, expand=True))
    if abs(k90 - k270) < ESIK_FARK:
        return 0, k90, k270
    return (90 if k90 > k270 else 270), k90, k270


def isle(girdi):
    """Tek sayfa (ayrı süreçte çalışır): [satır sözlüğü]; --uygula ise döndürür ve yedekler."""
    yol, uygula, yedek_klasoru = Path(girdi[0]), girdi[1], Path(girdi[2])
    satir = {"id": yol.stem, "dikey_oran": "", "k90": "", "k270": "", "karar": 0}
    try:
        im = Image.open(yol).convert("RGB")
        oran = dikey_oran(im)
        satir["dikey_oran"] = "" if oran is None else round(oran, 3)
        if oran is not None and oran >= ESIK_DIK:
            yon, k90, k270 = yon_sec(im)
            satir["k90"], satir["k270"], satir["karar"] = k90, k270, yon
            if yon and uygula:
                yedek_klasoru.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(yol, yedek_klasoru / yol.name)
                im.rotate(yon, expand=True).save(yol, format="JPEG", quality=95)
    except Exception as e:  # tek sayfa bozuksa tüm işi durdurma
        satir["hata"] = type(e).__name__
    return satir


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--klasor", default=str(KOK / "sayfalar"))
    ap.add_argument("--uygula", action="store_true", help="kararı resimlere yerinde uygula (orijinal yedeklenir)")
    ap.add_argument("--rapor", default=None)
    ap.add_argument("--isci", type=int, default=4)
    args = ap.parse_args()

    klasor = Path(args.klasor).expanduser()
    yollar = sorted(y for y in klasor.glob("*.jpg") if not y.name.endswith(".tmp.jpg"))
    gunluk = KOK / "yon_duzeltilen.csv"
    yapilan = {s["id"] for s in csv.DictReader(open(gunluk))} if gunluk.exists() else set()
    yollar = [y for y in yollar if y.stem not in yapilan]
    print(f"işlenecek sayfa: {len(yollar)} (günlükte döndürülmüş olarak kayıtlı, atlanan: {len(yapilan)})", flush=True)
    if not yollar:
        return
    yedek = KOK / "sayfalar_yonsuz"

    satirlar = []
    yeni_gunluk = args.uygula and not gunluk.exists()
    g = open(gunluk, "a", newline="") if args.uygula else None
    gw = csv.writer(g) if g else None
    if yeni_gunluk:
        gw.writerow(["id", "R"])
    ctx = multiprocessing.get_context("spawn")      # Apple Vision fork ile güvenli değil
    with ProcessPoolExecutor(args.isci, mp_context=ctx) as ex:
        for n, satir in enumerate(ex.map(isle, [(str(y), args.uygula, str(yedek)) for y in yollar], chunksize=8), 1):
            satirlar.append(satir)
            if g and satir["karar"]:
                gw.writerow([satir["id"], satir["karar"]])
                g.flush()
            if n % 250 == 0:
                print(f"  {n}/{len(yollar)}", flush=True)
    if g:
        g.close()

    rapor = Path(args.rapor) if args.rapor else KOK / "yon_raporu.csv"
    alanlar = ["id", "dikey_oran", "k90", "k270", "karar", "hata"]
    with open(rapor, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=alanlar, extrasaction="ignore")
        w.writeheader()
        w.writerows(satirlar)

    yan = [s for s in satirlar if s["dikey_oran"] != "" and s["dikey_oran"] >= ESIK_DIK]
    don = [s for s in satirlar if s["karar"]]
    print(f"sayfa: {len(satirlar)} | yan: {len(yan)} | yönü bulunup döndürülecek/döndürülen: {len(don)} "
          f"(90°: {sum(1 for s in don if s['karar'] == 90)}, 270°: {sum(1 for s in don if s['karar'] == 270)}) | "
          f"yan ama yönü belirsiz: {len(yan) - len(don)} | işlenemeyen: {sum(1 for s in satirlar if s.get('hata'))} | "
          f"{'UYGULANDI' if args.uygula else 'kuru çalışma, resimlere dokunulmadı'}")
    print(f"Rapor (yalnız sayılar): {rapor}", file=sys.stderr)


if __name__ == "__main__":
    main()
