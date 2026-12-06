"""Modal'da OCR web uç noktası (Oracle'daki trsm sunucusu çağırır). 1. SÜRÜM: Ollama + qwen3.5:9b.

Sonraki sürümde aynı uç nokta damıtılmış 2B modelle (LoRA birleştirilmiş, transformers) çalışacak;
sözleşme aynı kalır, böylece trsm/mobile_api/ocr.py değişmez.

Sözleşme:  POST <url>   gövde: ham JPEG   başlık: Authorization: Bearer <anahtar>
           yanıt: {"metin": "...", "model": "...", "okuma_sn": 12.3}
Resim ve metin hiçbir yerde saklanmaz ve günlüğe yazılmaz.

Kurulum (bir kez):
  modal secret create trsm-ocr-anahtar OCR_ANAHTAR=<uzun rastgele metin>
  modal run spikes/modal_ocr/modal_ocr.py::modeli_indir        # model Volume'da yoksa
Yayına alma:
  modal deploy spikes/modal_ocr/modal_servis.py
Oracle'da (trsm.service.d/ocr_modal.conf):
  TRSM_OCR_MODAL_URL=<deploy çıktısındaki adres>   TRSM_OCR_MODAL_TOKEN=<aynı anahtar>
"""
from __future__ import annotations

import base64
import json
import secrets
import subprocess
import time
import urllib.request

import modal

OLLAMA_SURUM = "0.40.12"  # Oracle sunucusundaki sürüm
MODEL = "qwen3.5:9b"
GPU = "L4"
BOSTA_BEKLEME_SN = 120
MAX_BAYT = 12 * 1024 * 1024

# trsm/mobile_api/ocr.py ile aynı talimat
TALIMAT = (
    "Görüntüdeki el yazısı veya basılı metni, gördüğün sırayla ve satır satır, "
    "olduğu gibi yaz. Düzeltme, özetleme, tamamlama veya yorum yapma; görüntüde "
    "olmayan hiçbir kelime ekleme. Okuyamadığın kelimenin yerine [?] yaz. "
    "Görüntüde okunabilir metin yoksa yalnızca [OKUNAMADI] yaz. Yalnızca metni yaz."
)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("curl", "ca-certificates", "zstd")
    .run_commands(f"curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION={OLLAMA_SURUM} sh")
    .pip_install("fastapi[standard]")
    .env({
        "OLLAMA_MODELS": "/modeller",
        "OLLAMA_HOST": "127.0.0.1:11434",
        "OLLAMA_KEEP_ALIVE": "-1",
        "OLLAMA_CONTEXT_LENGTH": "8192",
    })
)
depo = modal.Volume.from_name("trsm-ollama-modeller", create_if_missing=True)
app = modal.App("trsm-ocr", image=image)

with image.imports():  # yalnız Modal'daki imajda var; yerelde sessizce atlanır
    from fastapi import HTTPException, Request


def _ollama_baslat():
    surec = subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(240):
        try:
            urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1)
            return surec
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("Ollama başlamadı")


def _ollama(yol, govde, timeout=900):
    istek = urllib.request.Request(
        "http://127.0.0.1:11434" + yol, data=json.dumps(govde).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(istek, timeout=timeout) as yanit:
        return json.loads(yanit.read())


@app.cls(gpu=GPU, cpu=2, memory=16 * 1024, volumes={"/modeller": depo},
         secrets=[modal.Secret.from_name("trsm-ocr-anahtar")],
         scaledown_window=BOSTA_BEKLEME_SN, timeout=900)
class Servis:
    @modal.enter()
    def hazirla(self):
        import os

        self.anahtar = os.environ["OCR_ANAHTAR"]
        _ollama_baslat()
        _ollama("/api/generate", {"model": MODEL, "prompt": "merhaba", "stream": False,
                                  "think": False, "options": {"num_predict": 1}})

    @modal.fastapi_endpoint(method="POST", docs=False)
    async def oku(self, request: Request):
        giris = request.headers.get("authorization", "")
        if not secrets.compare_digest(giris, f"Bearer {self.anahtar}"):
            raise HTTPException(status_code=401, detail="yetkisiz")
        jpeg = await request.body()
        if not jpeg or len(jpeg) > MAX_BAYT:
            raise HTTPException(status_code=413, detail="resim boş ya da çok büyük")
        basla = time.time()
        r = _ollama("/api/chat", {
            "model": MODEL,
            "messages": [{"role": "user", "content": TALIMAT,
                          "images": [base64.b64encode(jpeg).decode()]}],
            "stream": False, "think": False,
            "options": {"temperature": 0, "num_predict": 1500},
        })
        return {"metin": r["message"]["content"].strip(), "model": MODEL,
                "okuma_sn": round(time.time() - basla, 1)}
