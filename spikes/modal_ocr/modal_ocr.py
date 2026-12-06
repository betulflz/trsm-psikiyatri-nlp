"""Modal'da (L4 GPU) Ollama + qwen3.5:9b ile OCR süresi ve maliyet ölçümü. YALNIZ SAHTE SAYFA.

Oracle'daki kurulumla aynı motor (Ollama) ve aynı model kullanılır; fark yalnız donanım.

1) Modeli bir kez kalıcı depoya indir (GPU'suz, birkaç sent):
     modal run spikes/modal_ocr/modal_ocr.py::modeli_indir
2) Ölçüm (soğuk başlangıç + sahte sayfalar):
     modal run spikes/modal_ocr/modal_ocr.py
   Sonuç: spikes/modal_ocr/sonuc/olcum_<zaman>.json
"""
import base64
import json
import subprocess
import time
import urllib.request
from pathlib import Path

import modal

OLLAMA_SURUM = "0.40.12"  # Oracle sunucusundaki sürüm
MODEL = "qwen3.5:9b"
GPU = "L4"
BOSTA_BEKLEME_SN = 120  # son istekten sonra kartın açık kalma süresi

# trsm/mobile_api/ocr.py ile aynı talimat
TALIMAT = (
    "Görüntüdeki el yazısı veya basılı metni, gördüğün sırayla ve satır satır, "
    "olduğu gibi yaz. Düzeltme, özetleme, tamamlama veya yorum yapma; görüntüde "
    "olmayan hiçbir kelime ekleme. Okuyamadığın kelimenin yerine [?] yaz. "
    "Görüntüde okunabilir metin yoksa yalnızca [OKUNAMADI] yaz. Yalnızca metni yaz."
)

# Modal fiyatları (modal.com/pricing, 27.11.2026)
FIYAT_SN = {"L4": 0.000222, "T4": 0.000164, "A10": 0.000306}
CPU_SN = 0.0000131
BELLEK_GIB_SN = 0.00000222
CPU_CEKIRDEK = 2
BELLEK_GIB = 16

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("curl", "ca-certificates", "zstd")
    .run_commands(f"curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION={OLLAMA_SURUM} sh")
    .env({
        "OLLAMA_MODELS": "/modeller",
        "OLLAMA_HOST": "127.0.0.1:11434",
        "OLLAMA_KEEP_ALIVE": "-1",
        "OLLAMA_CONTEXT_LENGTH": "8192",
    })
)
depo = modal.Volume.from_name("trsm-ollama-modeller", create_if_missing=True)
app = modal.App("trsm-ocr-deneme", image=image)


def _ollama_baslat():
    surec = subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(240):
        try:
            urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1)
            return surec
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("Ollama başlamadı")


def _istek(yol, govde, timeout=900):
    istek = urllib.request.Request(
        "http://127.0.0.1:11434" + yol,
        data=json.dumps(govde).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(istek, timeout=timeout) as yanit:
        return json.loads(yanit.read())


@app.function(volumes={"/modeller": depo}, cpu=2, memory=2048, timeout=1800)
def modeli_indir():
    _ollama_baslat()
    subprocess.run(["ollama", "pull", MODEL], check=True)
    depo.commit()
    return subprocess.run(["ollama", "list"], capture_output=True, text=True).stdout


@app.cls(gpu=GPU, cpu=CPU_CEKIRDEK, memory=BELLEK_GIB * 1024, volumes={"/modeller": depo},
         scaledown_window=BOSTA_BEKLEME_SN, timeout=900)
class Okuyucu:
    @modal.enter()
    def hazirla(self):
        basla = time.time()
        _ollama_baslat()
        _istek("/api/generate", {"model": MODEL, "prompt": "merhaba", "stream": False,
                                 "think": False, "options": {"num_predict": 1}})
        self.yukleme_sn = round(time.time() - basla, 1)
        self.ilk = True
        self.gpu_adi = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                                      capture_output=True, text=True).stdout.strip()

    @modal.method()
    def oku(self, jpeg: bytes) -> dict:
        basla = time.time()
        r = _istek("/api/chat", {
            "model": MODEL,
            "messages": [{"role": "user", "content": TALIMAT,
                          "images": [base64.b64encode(jpeg).decode()]}],
            "stream": False, "think": False,
            "options": {"temperature": 0, "num_predict": 1500},
        })
        sonuc = {
            "metin": r["message"]["content"].strip(),
            "okuma_sn": round(time.time() - basla, 1),
            "girdi_token": r.get("prompt_eval_count"),
            "girdi_sn": round(r.get("prompt_eval_duration", 0) / 1e9, 1),
            "cikti_token": r.get("eval_count"),
            "cikti_token_sn": round(r["eval_count"] / (r["eval_duration"] / 1e9), 1) if r.get("eval_duration") else None,
            "gpu": self.gpu_adi,
            "model_yukleme_sn": self.yukleme_sn if self.ilk else 0,
        }
        self.ilk = False
        return sonuc


def _duzenleme_uzakligi(a, b):
    onceki = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        simdiki = [i]
        for j, cb in enumerate(b, 1):
            simdiki.append(min(onceki[j] + 1, simdiki[j - 1] + 1, onceki[j - 1] + (ca != cb)))
        onceki = simdiki
    return onceki[-1]


def _karakter_hata_orani(dogru, okunan):
    norm = lambda s: " ".join(s.split())
    dogru, okunan = norm(dogru), norm(okunan)
    return round(_duzenleme_uzakligi(dogru, okunan) / max(len(dogru), 1), 3)


@app.local_entrypoint()
def main():
    klasor = Path(__file__).parent / "sahte_sayfalar"
    sayfalar = sorted(klasor.glob("*.jpg"))
    okuyucu = Okuyucu()
    satirlar = []
    toplam_basla = time.time()
    for i, yol in enumerate(sayfalar):
        basla = time.time()
        s = okuyucu.oku.remote(yol.read_bytes())
        s["sayfa"] = yol.stem
        s["uctan_uca_sn"] = round(time.time() - basla, 1)  # Mac -> Modal -> Mac, soğuk başlangıç dahil
        s["karakter_hata_orani"] = _karakter_hata_orani(yol.with_suffix(".txt").read_text("utf-8"), s["metin"])
        satirlar.append(s)
        print(f"{s['sayfa']:<22} uçtan uca {s['uctan_uca_sn']:>6} sn | okuma {s['okuma_sn']:>5} sn | "
              f"çıktı {s['cikti_token']} tk @ {s['cikti_token_sn']} tk/sn | CER {s['karakter_hata_orani']}"
              + (f" | model yükleme {s['model_yukleme_sn']} sn" if s["model_yukleme_sn"] else ""))
    toplam = time.time() - toplam_basla
    saniye_ucreti = FIYAT_SN[GPU] + CPU_CEKIRDEK * CPU_SN + BELLEK_GIB * BELLEK_GIB_SN
    sicak = [s["okuma_sn"] for s in satirlar[1:]] or [satirlar[0]["okuma_sn"]]
    ozet = {
        "gpu": satirlar[0]["gpu"],
        "sayfa": len(satirlar),
        "soguk_ilk_sayfa_sn": satirlar[0]["uctan_uca_sn"],
        "sicak_ortalama_okuma_sn": round(sum(sicak) / len(sicak), 1),
        "ortalama_cer": round(sum(s["karakter_hata_orani"] for s in satirlar) / len(satirlar), 3),
        "saniye_ucreti_usd": saniye_ucreti,
        "bu_deneme_tahmini_usd": round((toplam + BOSTA_BEKLEME_SN) * saniye_ucreti, 3),
        "sayfa_basi_sicak_usd": round(sum(sicak) / len(sicak) * saniye_ucreti, 5),
    }
    print(json.dumps(ozet, ensure_ascii=False, indent=2))
    cikis = Path(__file__).parent / "sonuc"
    cikis.mkdir(exist_ok=True)
    dosya = cikis / f"olcum_{time.strftime('%Y%m%d_%H%M%S')}.json"
    dosya.write_text(json.dumps({"ozet": ozet, "sayfalar": satirlar}, ensure_ascii=False, indent=2), "utf-8")
    print(f"-> {dosya}")
