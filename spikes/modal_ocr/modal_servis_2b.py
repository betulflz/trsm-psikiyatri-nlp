"""Modal'da OCR web uç noktası: damıtılmış Qwen3.5-2B (LoRA, 1280 px). modal_servis.py ile AYNI sözleşme.

Kaggle'daki kaggle_tahmin.ipynb ile aynı kod yolu (Unsloth FastVisionModel, aynı talimat ve çözümleme
ayarları) kullanılır; böylece ölçülen doğruluk burada da geçerlidir.

Sözleşme:  POST <url>   gövde: ham JPEG   başlık: Authorization: Bearer <anahtar>
           yanıt: {"metin": "...", "model": "...", "okuma_sn": 12.3}
Resim ve metin hiçbir yerde saklanmaz ve günlüğe yazılmaz.

Kurulum (bir kez):
  modal secret create trsm-ocr-anahtar OCR_ANAHTAR=<anahtar>      (9B uç noktasıyla ortak)
  modal volume put trsm-lora <yerel lora klasörü> /lora_qwen35_2b_ocr_1280
Yayına alma:
  modal deploy spikes/modal_ocr/modal_servis_2b.py
"""
from __future__ import annotations

import glob
import secrets
import time
from pathlib import Path

import modal

TABAN_MODEL = "unsloth/Qwen3.5-2B"
LORA_KLASORU = "/lora/lora_qwen35_2b_ocr_1280"
MODEL_ADI = "qwen3.5-2b-lora-1280"
UZUN_KENAR = 1280  # eğitimdekiyle aynı olmalı
EN_FAZLA_TOKEN = 1400
GPU = "L4"
BOSTA_BEKLEME_SN = 120
MAX_BAYT = 12 * 1024 * 1024

TALIMAT = (
    "Görüntüdeki el yazısı veya basılı metni, gördüğün sırayla ve satır satır, "
    "olduğu gibi yaz. Düzeltme, özetleme, tamamlama veya yorum yapma; görüntüde "
    "olmayan hiçbir kelime ekleme. Okuyamadığın kelimenin yerine [?] yaz. "
    "Görüntüde okunabilir metin yoksa yalnızca [OKUNAMADI] yaz. Yalnızca metni yaz."
)


def _tabani_indir():
    from huggingface_hub import snapshot_download

    snapshot_download(TABAN_MODEL)


image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("unsloth", "fastapi[standard]", "pillow")
    .run_commands("pip install --upgrade --no-deps unsloth_zoo")
    .run_function(_tabani_indir)  # taban model imaja gömülür: soğuk başlangıçta indirme yok
)
lora = modal.Volume.from_name("trsm-lora")
app = modal.App("trsm-ocr-2b", image=image)

with image.imports():  # yalnız Modal'daki imajda var; yerelde sessizce atlanır
    import io

    from fastapi import HTTPException, Request
    from PIL import Image


@app.cls(gpu=GPU, cpu=2, memory=16 * 1024, volumes={"/lora": lora},
         secrets=[modal.Secret.from_name("trsm-ocr-anahtar")],
         scaledown_window=BOSTA_BEKLEME_SN, timeout=900)
class Servis:
    @modal.enter()
    def hazirla(self):
        import os

        from unsloth import FastVisionModel

        self.anahtar = os.environ["OCR_ANAHTAR"]
        bulunan = glob.glob(f"{LORA_KLASORU}/**/adapter_config.json", recursive=True)
        if not bulunan:
            raise RuntimeError("LoRA klasörü Volume'da bulunamadı")
        self.model, self.tokenizer = FastVisionModel.from_pretrained(
            str(Path(bulunan[0]).parent), load_in_4bit=False)
        FastVisionModel.for_inference(self.model)

    def _oku(self, jpeg: bytes) -> str:
        with Image.open(io.BytesIO(jpeg)) as kaynak:
            resim = kaynak.convert("RGB")
        resim.thumbnail((UZUN_KENAR, UZUN_KENAR))
        mesaj = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": TALIMAT}]}]
        girdi = self.tokenizer.apply_chat_template(mesaj, add_generation_prompt=True)
        t = self.tokenizer(resim, girdi, add_special_tokens=False, return_tensors="pt").to("cuda")
        cikti = self.model.generate(**t, max_new_tokens=EN_FAZLA_TOKEN, do_sample=False,
                                    repetition_penalty=1.05, use_cache=True)
        return self.tokenizer.decode(cikti[0][t["input_ids"].shape[1]:], skip_special_tokens=True).strip()

    @modal.fastapi_endpoint(method="POST", docs=False)
    async def oku(self, request: Request):
        giris = request.headers.get("authorization", "")
        if not secrets.compare_digest(giris, f"Bearer {self.anahtar}"):
            raise HTTPException(status_code=401, detail="yetkisiz")
        jpeg = await request.body()
        if not jpeg or len(jpeg) > MAX_BAYT:
            raise HTTPException(status_code=413, detail="resim boş ya da çok büyük")
        basla = time.time()
        try:
            metin = self._oku(jpeg)
        except Exception:
            raise HTTPException(status_code=500, detail="okuma hatası") from None  # ayrıntı günlüğe yazılmaz
        return {"metin": metin, "model": MODEL_ADI, "okuma_sn": round(time.time() - basla, 1)}
