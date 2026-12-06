"""Maskeli arşiv sayfalarını Modal'da (10 × L4, kart başına 4 eşzamanlı istek) toplu okur.

Girdi : ~/trsm_toplu_ocr/sayfalar/*.jpg  (toplu_hazirla.py hazirla ile üretilir, maskeli)
Çıktı : ~/trsm_toplu_ocr/ocr_sonuc.jsonl  (her satır: id, metin, süreler). Yalnız yerelde kalır.
Kaldığı yerden devam eder: çıktıda olan id'ler atlanır, hata alanlar sonraki çalıştırmada tekrar denenir.

GİZLİLİK: Ekrana yalnız sayı yazar; metin yazdırmaz.

  modal run spikes/modal_ocr/toplu_ocr.py                 # hepsi
  modal run spikes/modal_ocr/toplu_ocr.py --sinir 40      # önce 40 sayfa ile dene
"""
import base64
import os
import json
import subprocess
import time
import urllib.request
from pathlib import Path

import modal

OLLAMA_SURUM = "0.40.12"
MODEL = "qwen3.5:9b"
KART_SAYISI = 10        # Starter planı sınırı
KART_BASI_ESZAMANLI = 2
KART_TURLERI = ["L4", "A10", "L40S"]  # L4 yoksa sıradaki denenir
TALIMAT = (
    "Görüntüdeki el yazısı veya basılı metni, gördüğün sırayla ve satır satır, "
    "olduğu gibi yaz. Düzeltme, özetleme, tamamlama veya yorum yapma; görüntüde "
    "olmayan hiçbir kelime ekleme. Okuyamadığın kelimenin yerine [?] yaz. "
    "Görüntüde okunabilir metin yoksa yalnızca [OKUNAMADI] yaz. Yalnızca metni yaz."
)
SANIYE_UCRETI = 0.000542 + 2 * 0.0000131 + 16 * 0.00000222  # en kötü durum: L40S

KLASOR = Path(os.environ.get("TRSM_TOPLU_KLASOR", Path.home() / "trsm_toplu_ocr"))

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("curl", "ca-certificates", "zstd")
    .run_commands(f"curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION={OLLAMA_SURUM} sh")
    .env({
        "OLLAMA_MODELS": "/modeller",
        "OLLAMA_HOST": "127.0.0.1:11434",
        "OLLAMA_KEEP_ALIVE": "-1",
        "OLLAMA_CONTEXT_LENGTH": "8192",
        "OLLAMA_NUM_PARALLEL": str(KART_BASI_ESZAMANLI),
    })
)
depo = modal.Volume.from_name("trsm-ollama-modeller", create_if_missing=True)
app = modal.App("trsm-toplu-ocr", image=image)


def _istek(yol, govde, timeout=900):
    istek = urllib.request.Request("http://127.0.0.1:11434" + yol, data=json.dumps(govde).encode(),
                                   headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(istek, timeout=timeout) as yanit:
        return json.loads(yanit.read())


def _dongu_mu(r):
    satirlar = [l for l in r["message"]["content"].splitlines() if l.strip()]
    if r.get("done_reason") == "length":
        return True
    return len(satirlar) >= 30 and len(set(satirlar)) / len(satirlar) < 0.3


@app.cls(gpu=KART_TURLERI, cpu=2, memory=16 * 1024, volumes={"/modeller": depo},
         max_containers=KART_SAYISI, scaledown_window=60, timeout=1200)
@modal.concurrent(max_inputs=KART_BASI_ESZAMANLI)
class Okuyucu:
    @modal.enter()
    def hazirla(self):
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(240):
            try:
                urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1)
                break
            except Exception:
                time.sleep(0.5)
        _istek("/api/generate", {"model": MODEL, "prompt": "merhaba", "stream": False,
                                 "think": False, "options": {"num_predict": 1}})

    def _cagir(self, jpeg_b64, secenek):
        return _istek("/api/chat", {
            "model": MODEL,
            "messages": [{"role": "user", "content": TALIMAT, "images": [jpeg_b64]}],
            "stream": False, "think": False, "options": secenek,
        })

    @modal.method()
    def oku(self, sayfa_id: str, jpeg: bytes) -> dict:
        basla = time.time()
        b64 = base64.b64encode(jpeg).decode()
        r = self._cagir(b64, {"temperature": 0, "num_predict": 1400})
        tekrar = False
        if _dongu_mu(r):
            # Qwen bazen aynı satırı tekrarlayan döngüye giriyor: tekrar cezasıyla bir kez daha dene.
            tekrar = True
            r = self._cagir(b64, {"temperature": 0.2, "num_predict": 1400,
                                   "repeat_penalty": 1.15, "repeat_last_n": 256})
        return {"id": sayfa_id, "metin": r["message"]["content"].strip(),
                "okuma_sn": round(time.time() - basla, 1),
                "girdi_token": r.get("prompt_eval_count"), "cikti_token": r.get("eval_count"),
                "tekrar_denendi": tekrar, "dongu": _dongu_mu(r),
                "yarim_kaldi": r.get("done_reason") == "length"}


@app.local_entrypoint()
def main(sinir: int = 0):
    # trsm paketi yalnız yerelde gerekir (Modal kabına gönderilmez): bu yüzden burada içe aktarılır.
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from trsm.ocr_postprocess import cut_repetition
    cikti = KLASOR / "ocr_sonuc.jsonl"
    yapilan = set()
    if cikti.exists():
        for satir in cikti.read_text("utf-8").splitlines():
            if satir.strip():
                yapilan.add(json.loads(satir)["id"])
    bekleyen = [y for y in (KLASOR / "sayfalar").glob("*.jpg")
                if y.stem not in yapilan and not y.name.endswith(".tmp.jpg")]
    hedef = min(len(bekleyen), sinir) if sinir else len(bekleyen)
    print(f"yapılmış {len(yapilan)}, bu çalıştırmada {hedef} sayfa")
    if not hedef:
        return
    bekleyen = sorted(bekleyen)[:hedef]
    ids = [y.stem for y in bekleyen]
    veriler = (y.read_bytes() for y in bekleyen)  # belleğe hepsini birden almamak için
    basla = time.time()
    tamam = hata = yarim = 0
    toplam_okuma = 0.0
    with open(cikti, "a", encoding="utf-8") as f:
        for s in Okuyucu().oku.map(ids, veriler, order_outputs=False, return_exceptions=True):
            if isinstance(s, Exception):
                hata += 1
                continue
            kesik = cut_repetition(s["metin"])
            if kesik != s["metin"]:  # tekrar döngüsü: ilk kopyadan sonrası atılır, "dongu" bayrağı korunur
                s["metin"] = kesik
                s["dongu_kesildi"] = True
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
            f.flush()
            tamam += 1
            yarim += s["dongu"]
            toplam_okuma += s["okuma_sn"]
            if tamam % 100 == 0 or tamam + hata == hedef:
                gecen = time.time() - basla
                hiz = tamam / gecen * 60
                kalan_dk = (hedef - tamam - hata) / max(hiz, 0.01)
                print(f"{tamam}/{hedef} bitti | hata {hata} | döngü {yarim} | {hiz:.0f} sayfa/dk | "
                      f"geçen {gecen / 60:.1f} dk | kalan ~{kalan_dk:.0f} dk", flush=True)
    gecen = time.time() - basla
    print(f"BİTTİ: {tamam} sayfa, {hata} hata, {yarim} döngüde kalan, {gecen / 60:.1f} dk; "
          f"ortalama okuma {toplam_okuma / max(tamam, 1):.1f} sn; "
          f"tahmini maliyet ≤ ${gecen * KART_SAYISI * SANIYE_UCRETI:.2f} (10 kart sürekli açık, hepsi L40S varsayımı; gerçek tutar panelde)")
