"""OCR modellerini elle düzeltilmiş test sayfalarına göre ölçer.

Gerçek doğru metin: ~/trsm_kaggle_paket/test_duzeltilmis.jsonl (Betül'ün düzeltmeleri).
Karşılaştırılan modeller:
  - 9b: öğretmen (test.jsonl içindeki metin; otomatik eklenir)
  - ad=dosya.jsonl: her satırı {"id": ..., "text": ...} olan tahmin dosyaları
    (Kaggle'da kaggle_tahmin.ipynb üretir; "metin" anahtarı da kabul edilir)

Ölçüler (hepsi kelime düzeyinde, boşlukla bölünmüş):
  - hata: düzenleme mesafesi / doğru metin uzunluğu. Doğru metindeki [?] her kelimeyle eşleşir (joker).
  - Alan bazlı yakalama: doğru metindeki tarih, doz (mg...), ilaç adı kelimelerinin kaçı tahminde var.
    Tarih iki ölçütle verilir: "tarih" gün/ay/yıl eşleşirse doğru sayar (ayraç / - . fark etmez, 2 haneli yıl
    2000/1900'e tamamlanır); "tarih_kati" eski ölçüt, yazılışın birebir aynı olmasını ister.
  - Sayfa grupları: anket (kutu işaretli, [X]/[ ] içeren) ve diğer. Modeller kutuları yazmadığı için
    anket sayfaları ayrı raporlanır.
  - Döngü: tahmin doğru metnin 2 katından uzunsa ya da aynı 5 kelimelik dizi 4+ kez geçiyorsa.

GİZLİLİK: Ekrana ve sayfa tablosuna yalnız sayılar yazılır; metin yazılmaz.

  uv run python spikes/modal_ocr/olcum_degerlendir.py \
      --model 2b_ilk=~/trsm_kaggle_paket/tahmin_2b_ilk.jsonl \
      --model 2b_egitimsiz=~/trsm_kaggle_paket/tahmin_2b_egitimsiz.jsonl
"""
import argparse
import csv
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

PAKET = Path.home() / "trsm_kaggle_paket"
KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK))
from trsm.ocr_postprocess import cut_repetition  # noqa: E402

TARIH = re.compile(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}")
TARIH_PARCALA = re.compile(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})")
DOZ = re.compile(r"(\d+(?:[.,]\d+)?)\s*(mg|mcg|µg|gr|g|ml|iu)\b", re.I)
KUTU = re.compile(r"\[(?:X|x| )\]")


def oku_jsonl(yol):
    kayit = {}
    for s in Path(yol).expanduser().read_text("utf-8").splitlines():
        if s.strip():
            r = json.loads(s)
            kayit[r["id"]] = r.get("metin", r.get("text", ""))  # aynı id iki kez ise sonuncusu
    return kayit


def kelimeler(metin):
    return metin.split()


def duzenleme(ref, hip):
    """Kelime düzeyinde düzenleme mesafesi; ref'teki '[?]' her hip kelimesiyle eşleşir."""
    onceki = list(range(len(hip) + 1))
    for i, a in enumerate(ref, 1):
        su = [i]
        for j, b in enumerate(hip, 1):
            maliyet = 0 if (a == b or a == "[?]") else 1
            su.append(min(onceki[j] + 1, su[j - 1] + 1, onceki[j - 1] + maliyet))
        onceki = su
    return onceki[-1]


def dongu_mu(ref, hip):
    if len(hip) > 2 * max(len(ref), 20):
        return True
    ngram = Counter(tuple(hip[i:i + 5]) for i in range(len(hip) - 4))
    return bool(ngram) and max(ngram.values()) >= 4


def dongu_kes(metin):
    """Ortak uygulama: trsm.ocr_postprocess.cut_repetition (sunucu işçisiyle aynı kural)."""
    return " ".join(cut_repetition(metin).split())


def kenar_temizle(k):
    return k.strip(".,;:()'\"").lower()


def ilac_adlari():
    adlar = set()
    yol = KOK / "data" / "ilac_sozluk_seed.csv"
    if yol.exists():
        with open(yol, encoding="utf-8") as f:
            for satir in csv.DictReader(f):
                for ad in [satir["resmi_ad"], *(satir.get("varyasyonlar") or "").split("|")]:
                    for t in ad.split():
                        if len(t) >= 4:
                            adlar.add(kenar_temizle(t))
    return adlar


def tarih_normal(m):
    """Ayraçtan bağımsız (gün, ay, yıl) üçlüsü; 2 haneli yıl 50'den küçükse 2000'li, değilse 1900'lü sayılır."""
    gun, ay, yil = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if yil < 100:
        yil += 2000 if yil < 50 else 1900
    return (gun, ay, yil)


def alanlar(metin, ilaclar):
    """Metindeki tarih, doz ve ilaç adı dizgilerini sayaç olarak döndürür."""
    tarih_kati = Counter(m.group(0) for m in TARIH.finditer(metin))
    tarih = Counter(tarih_normal(m) for m in TARIH_PARCALA.finditer(metin))
    doz = Counter(f"{m.group(1).replace(',', '.')}{m.group(2).lower()}" for m in DOZ.finditer(metin))
    ilac = Counter(kenar_temizle(k) for k in kelimeler(metin) if kenar_temizle(k) in ilaclar)
    return {"tarih": tarih, "tarih_kati": tarih_kati, "doz": doz, "ilac": ilac}


def yakalama(ref_alan, hip_alan):
    """Doğru metindeki değerlerin kaçı tahminde var (çoklu küme kesişimi). (bulunan, toplam)"""
    toplam = sum(ref_alan.values())
    return sum((ref_alan & hip_alan).values()), toplam


ALANLAR = ("tarih", "tarih_kati", "doz", "ilac")


def ozet(degerler):
    if not degerler:
        return {"sayfa": 0}
    return {"sayfa": len(degerler), "ortalama": round(statistics.mean(degerler), 4),
            "medyan": round(statistics.median(degerler), 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", action="append", default=[], metavar="AD=DOSYA",
                    help="tahmin dosyası; birden çok kez verilebilir")
    ap.add_argument("--duzeltilmis", default=str(PAKET / "test_duzeltilmis.jsonl"))
    ap.add_argument("--cikis", default=str(PAKET / "olcum_sonuc"))
    ap.add_argument("--ogretmen", default=str(PAKET / "test.jsonl"), help="9B metinlerinin bulunduğu dosya")
    ap.add_argument("--dongu-kes", action="store_true",
                    help="tahminlerde tekrar döngüsünü keserek ölç (tüm modellere aynı uygulanır)")
    args = ap.parse_args()

    dogru = oku_jsonl(args.duzeltilmis)
    bos_ref = {i for i, m in dogru.items() if not m.strip()}
    dogru = {i: m for i, m in dogru.items() if i not in bos_ref}
    modeller = {"9b": oku_jsonl(args.ogretmen)}
    for m in args.model:
        ad, _, yol = m.partition("=")
        modeller[ad] = oku_jsonl(yol)
    if args.dongu_kes:
        modeller = {ad: {i: dongu_kes(m) for i, m in t.items()} for ad, t in modeller.items()}

    ilaclar = ilac_adlari()
    anket = {i for i, m in dogru.items() if KUTU.search(m)}
    ref_alan = {i: alanlar(m, ilaclar) for i, m in dogru.items()}
    print(f"düzeltilmiş sayfa: {len(dogru)} (boş doğru metin atlandı: {len(bos_ref)}), "
          f"anket sayfası: {len(anket)}, ilaç sözlüğü: {len(ilaclar)} kelime")

    Path(args.cikis).mkdir(parents=True, exist_ok=True)
    rapor = {}
    for ad, tahmin in modeller.items():
        satirlar, eksik = [], 0
        for sid, ref_metin in dogru.items():
            if sid not in tahmin:
                eksik += 1
                continue
            ref, hip = kelimeler(ref_metin), kelimeler(tahmin[sid])
            hata = duzenleme(ref, hip) / max(len(ref), 1)
            hip_alan = alanlar(tahmin[sid], ilaclar)
            satir = {"id": sid, "anket": sid in anket, "ref_kelime": len(ref), "hip_kelime": len(hip),
                     "hata": round(hata, 4), "dongu": dongu_mu(ref, hip)}
            for alan in ALANLAR:
                b, t = yakalama(ref_alan[sid][alan], hip_alan[alan])
                satir[f"{alan}_bulunan"], satir[f"{alan}_toplam"] = b, t
            satirlar.append(satir)

        diger = [s for s in satirlar if not s["anket"]]
        anketler = [s for s in satirlar if s["anket"]]
        dongusuz = [s for s in satirlar if not s["dongu"]]
        r = {"degerlendirilen": len(satirlar), "tahmini_olmayan": eksik,
             "dongu_sayfasi": sum(s["dongu"] for s in satirlar),
             "hata_hepsi": ozet([s["hata"] for s in satirlar]),
             "hata_dongusuz": ozet([s["hata"] for s in dongusuz]),
             "hata_diger_sayfalar": ozet([s["hata"] for s in diger]),
             "hata_anket_sayfalari": ozet([s["hata"] for s in anketler])}
        for alan in ALANLAR:
            b = sum(s[f"{alan}_bulunan"] for s in satirlar)
            t = sum(s[f"{alan}_toplam"] for s in satirlar)
            r[f"{alan}_yakalama"] = f"{b}/{t} (%{round(100 * b / t, 1) if t else '-'})"
        rapor[ad] = r

        with open(Path(args.cikis) / f"sayfa_{ad}.csv", "w", newline="", encoding="utf-8") as f:
            if satirlar:
                w = csv.DictWriter(f, fieldnames=list(satirlar[0]))
                w.writeheader()
                w.writerows(satirlar)

    print(json.dumps(rapor, ensure_ascii=False, indent=2))
    (Path(args.cikis) / "ozet.json").write_text(json.dumps(rapor, ensure_ascii=False, indent=2), "utf-8")
    print(f"\nSayfa tabloları ve özet: {args.cikis}", file=sys.stderr)


if __name__ == "__main__":
    main()
