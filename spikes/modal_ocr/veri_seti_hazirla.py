"""Toplu OCR sonucundan damıtma veri seti (Kaggle paketi) hazırlar.

- Bölme HASTAYA göre: aynı hastanın sayfaları tek kümede (eğitim %80 / doğrulama %10 / test %10).
- Metin temizliği: trsm.deidentification (etiketli kimlik, TC, telefon...) + klasör/PDF adındaki
  isim parçaları (tam ve yakın eşleşme) -> [İSİM].
- Döngüde kalan, boş ve [OKUNAMADI] sayfalar eğitime girmez.
- Pakette hasta adı, klasör ya da PDF yolu YOKTUR; yalnız rastgele sayfa kimliği, resim, metin.
- Test kümesinden düzeltme için en çok N sayfa (hasta başına en çok 3) seçilir.

GİZLİLİK: Ekrana yalnız sayı yazar. Çıktı: ~/trsm_kaggle_paket/ ve ~/trsm_kaggle_paket.zip

  uv run python spikes/modal_ocr/veri_seti_hazirla.py
"""
import argparse
import difflib
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trsm.deidentification import deidentify, mask_names  # noqa: E402
from trsm.ocr_postprocess import cut_repetition  # noqa: E402

KAYNAK = Path.home() / "trsm_toplu_ocr"
PAKET = Path.home() / "trsm_kaggle_paket"
DURAK = {"rapor", "epikriz", "dosya", "form", "sayfa", "tarama", "scan", "hasta", "yeni", "eski",
         "kopya", "pdf", "son", "ilk", "devam", "mugla", "trsm", "dosyasi", "belge", "ekler"}


def norm(s):
    s = unicodedata.normalize("NFC", s).replace("İ", "i").replace("I", "ı").lower()
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def isim_parcalari(pdf):
    p = Path(pdf)
    return {t for t in re.findall(r"[^\W\d_]+", norm(f"{p.parent.name} {p.stem}")) if len(t) >= 3 and t not in DURAK}


def kume(hasta_anahtari, tohum):
    kova = int(hashlib.sha256(f"{tohum}:{hasta_anahtari}".encode()).hexdigest(), 16) % 100
    return "egitim" if kova < 80 else ("dogrulama" if kova < 90 else "test")


def temizle(metin, pdf):
    parcalar = isim_parcalari(pdf)
    sonuc = deidentify(metin)
    metin, n_isim = mask_names(sonuc["metin"], [Path(pdf).parent.name] + sorted(parcalar))
    # OCR'ın harf hatalı okuduğu isimler için yakın eşleşme (4+ harf).
    def yakin(m):
        k = m.group(0)
        if len(k) >= 4 and difflib.get_close_matches(norm(k), parcalar, n=1, cutoff=0.85):
            return "[İSİM]"
        return k
    metin2 = re.sub(r"[A-Za-zÇĞİÖŞÜçğıöşü]+", yakin, metin)
    n_yakin = metin2.count("[İSİM]") - metin.count("[İSİM]")
    return metin2, sum(sonuc["temizlenen"].values()), n_isim + n_yakin


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tohum", type=int, default=2026)
    ap.add_argument("--duzeltme", type=int, default=200)
    ap.add_argument("--metin-yalniz", action="store_true",
                    help="Resimleri yeniden kopyalama ve zip üretme: yalnız egitim/dogrulama/test.jsonl yenilenir "
                         "(sayfa kümesi aynı kalacaksa; Kaggle'a yalnız bu 3 dosya yüklenir).")
    args = ap.parse_args()

    harita = {}
    for satir in (KAYNAK / "sayfa_listesi.jsonl").read_text("utf-8").splitlines():
        k = json.loads(satir)
        harita[k["id"]] = k["pdf"]
    sonuclar = {}
    for satir in (KAYNAK / "ocr_sonuc.jsonl").read_text("utf-8").splitlines():
        if satir.strip():
            s = json.loads(satir)
            sonuclar[s["id"]] = s  # aynı id iki kez varsa sonuncusu geçerli

    # PAKET içinde elle emek verilmiş ve ölçüm dosyaları var (test_duzeltilmis.jsonl, duzeltme_secimi.txt,
    # tahmin_*.jsonl, olcum_sonuc*). Bunlar ASLA silinmez; yalnız üretilen dosyalar yenilenir.
    # Yenilenenlerin küçük dosya yedeği alınır (resimler yedeklenmez: KAYNAK/sayfalar içinde zaten var).
    URETILEN = ("egitim.jsonl", "dogrulama.jsonl", "test.jsonl")
    if PAKET.exists():
        yedek = Path.home() / f"trsm_kaggle_paket_yedek_{datetime.now():%Y%m%d_%H%M%S}"
        yedek.mkdir()
        for f in PAKET.iterdir():
            if f.name == "images":
                continue
            if f.is_dir():
                shutil.copytree(f, yedek / f.name)
            else:
                shutil.copy2(f, yedek / f.name)
        print(f"yedek: {yedek.name}", file=sys.stderr)
        for ad in URETILEN:
            (PAKET / ad).unlink(missing_ok=True)
        if not args.metin_yalniz:
            shutil.rmtree(PAKET / "images", ignore_errors=True)
    (PAKET / "images").mkdir(parents=True, exist_ok=True)
    kumeler = defaultdict(list)
    say = Counter()
    for sid, s in sorted(sonuclar.items()):
        pdf = harita.get(sid)
        if pdf is None:
            say["eslesmeyen"] += 1
            continue
        metin = s["metin"].strip()
        if s.get("dongu") or s.get("yarim_kaldi"):
            say["dongu_atlandi"] += 1
            continue
        if not metin or metin == "[OKUNAMADI]":
            say["bos_atlandi"] += 1
            continue
        kesik = cut_repetition(metin)  # döngüye girmiş ama bayrağı yakalanmamış sayfalarda tekrarı at
        say["tekrar_kesilen_sayfa"] += kesik != metin
        metin, n_etiket, n_isim = temizle(kesik, pdf)
        say["etiketli_temizlenen"] += n_etiket
        say["isim_temizlenen"] += n_isim
        say["isim_iceren_sayfa"] += n_isim > 0
        hasta = norm(Path(pdf).parent.name)
        k = kume(hasta, args.tohum)
        if not args.metin_yalniz:
            shutil.copyfile(KAYNAK / "sayfalar" / f"{sid}.jpg", PAKET / "images" / f"{sid}.jpg")
        kumeler[k].append({"id": sid, "image": f"images/{sid}.jpg", "text": metin, "_hasta": hasta})
        say[k] += 1

    for k, satirlar in kumeler.items():
        with open(PAKET / f"{k}.jsonl", "w", encoding="utf-8") as f:
            for r in satirlar:
                f.write(json.dumps({x: r[x] for x in ("id", "image", "text")}, ensure_ascii=False) + "\n")

    # Düzeltme seçimi: test kümesinden, hasta başına en çok 3 sayfa.
    secim_yolu = PAKET / "duzeltme_secimi.txt"
    if secim_yolu.exists():
        # Mevcut seçim korunur (elle düzeltilen sayfalar bu listeden).
        secim = [x.strip() for x in secim_yolu.read_text("utf-8").splitlines() if x.strip()]
        testte = {str(r["id"]) for r in kumeler["test"]}
        say["secim_testte_degil"] = sum(1 for x in secim if x not in testte)
        say["secim_korundu"] = len(secim)
        _zip_yaz(kumeler, say, secim, not args.metin_yalniz)
        return
    rnd = random.Random(args.tohum)
    test = kumeler["test"][:]
    rnd.shuffle(test)
    hasta_sayaci, secim = Counter(), []
    for r in test:
        if hasta_sayaci[r["_hasta"]] < 3:
            hasta_sayaci[r["_hasta"]] += 1
            secim.append(r["id"])
        if len(secim) >= args.duzeltme:
            break
    secim_yolu.write_text("\n".join(secim) + "\n", "utf-8")
    _zip_yaz(kumeler, say, secim, not args.metin_yalniz)


def _zip_yaz(kumeler, say, secim, zip_yap=True):
    hasta_sayisi = {k: len({r["_hasta"] for r in v}) for k, v in kumeler.items()}
    eksik = sum(not (PAKET / r["image"]).exists() for v in kumeler.values() for r in v)
    if eksik:
        raise SystemExit(f"{eksik} resim pakette yok; --metin-yalniz kullanmayın, tam üretin.")
    sonuc = {"sayac": dict(say), "hasta_sayisi": hasta_sayisi, "duzeltme_secimi": len(secim)}
    if zip_yap:
        zip_yolu = Path.home() / "trsm_kaggle_paket.zip"
        zip_yolu.unlink(missing_ok=True)
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(PAKET), str(zip_yolu)], check=True)
        sonuc["zip_mb"] = round(zip_yolu.stat().st_size / 1e6, 1)
    print(json.dumps(sonuc, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
