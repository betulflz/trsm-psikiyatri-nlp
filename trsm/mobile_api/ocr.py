"""Rapor fotoğraflarını Ollama'daki görsel destekli Qwen ile okur.

CPU sunucusunda bir sayfa dakikalar sürdüğü için okuma arka planda, sırayla
yapılır: istek iş numarası döner, mobil sonucu bu numarayla sorar.
Fotoğraf yalnızca bellekte tutulur ve okunduktan sonra bırakılır. Qwen'in ham çıktısı
saklanmaz; kimlik bilgileri silinmiş metin tutulur (bkz. trsm.deidentification).
"""
import io
import json
import logging
import os
import queue
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

from trsm.deidentification import deidentify
from trsm.ocr_postprocess import cut_repetition
from trsm.ollama_support import get_ollama_client, think_kwargs

log = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 12 * 1024 * 1024
# Görüntü kodlayıcı süresi piksel sayısıyla hızla artar (CPU'da 1280 px ≈ 15 dk, 896 px ≈ 7 dk).
MAX_SIDE = int(os.getenv("TRSM_OCR_MAX_SIDE", "1280"))
MIN_CROP = 0.05
MAX_WAITING = 10
MAX_MODAL_RESPONSE_BYTES = 1024 * 1024
MAX_OCR_TEXT_CHARS = 50_000
KEEP_SECONDS = 3600
OCR_MODEL = os.getenv("TRSM_OCR_MODEL", os.getenv("TRSM_LLM_MODEL", "qwen3.5:9b"))

# Talimat belgenin türünü söylemez: "psikiyatri notu" demek, model okuyamadığında
# ya da alakasız bir sayfada psikiyatrik metin uydurmasına yol açtı (29.10.2026).
TALIMAT = (
    "Görüntüdeki el yazısı veya basılı metni, gördüğün sırayla ve satır satır, "
    "olduğu gibi yaz. Düzeltme, özetleme, tamamlama veya yorum yapma; görüntüde "
    "olmayan hiçbir kelime ekleme. Okuyamadığın kelimenin yerine [?] yaz. "
    "Görüntüde okunabilir metin yoksa yalnızca [OKUNAMADI] yaz. Yalnızca metni yaz."
)


class OcrText(str):
    """Okunan metin; hangi motorun okuduğunu ``motor`` özelliğinde taşır."""

    motor = None

    def __new__(cls, text, motor=None):
        obj = super().__new__(cls, text)
        obj.motor = motor
        return obj


class OcrError(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


def parse_crop(raw):
    """Mobilden gelen ``{"x","y","w","h"}`` (0–1 oranları) kırpma alanını doğrular."""
    if raw in (None, ""):
        return None
    if isinstance(raw, str) and len(raw) > 200:
        raise OcrError("Kırpma alanı geçersiz.", 400)
    try:
        crop = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(crop, dict):
            raise TypeError
        x, y, w, h = (float(crop[k]) for k in ("x", "y", "w", "h"))
    except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
        raise OcrError("Kırpma alanı geçersiz.", 400) from None
    # NaN ve sonsuz değerler bu karşılaştırmalardan geçemez.
    if not (0 <= x < 1 and 0 <= y < 1 and MIN_CROP <= w and MIN_CROP <= h and x + w <= 1.001 and y + h <= 1.001):
        raise OcrError("Kırpma alanı geçersiz.", 400)
    return (x, y, min(w, 1 - x), min(h, 1 - y))


def prepare_image(data, crop=None):
    """Fotoğrafı doğrular, döndürür, gerekirse kırpar, küçültür ve JPEG baytı olarak döner."""
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise OcrError("Fotoğraf boş veya 12 MB sınırını aşıyor.", 413)
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(io.BytesIO(data)) as source:
                if source.width * source.height > 25_000_000:
                    raise OcrError("Fotoğraf en fazla 25 megapiksel olabilir.", 400)
                source.load()
                image = ImageOps.exif_transpose(source).convert("RGB")
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
                Image.DecompressionBombWarning) as exc:
            raise OcrError("Fotoğraf okunamadı. JPEG veya PNG seçin.", 400) from exc
    if crop is not None:
        x, y, w, h = crop
        left, top = round(x * image.width), round(y * image.height)
        right, bottom = round((x + w) * image.width), round((y + h) * image.height)
        if right - left < 16 or bottom - top < 16:
            raise OcrError("Kırpma alanı çok küçük.", 400)
        image = image.crop((left, top, right, bottom))
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=90)
    return output.getvalue()


def read_with_qwen(jpeg):
    client = get_ollama_client(timeout=float(os.getenv("TRSM_OCR_TIMEOUT", "1200")))
    if client is None:
        raise OcrError("Sunucuda ollama paketi kurulu değil.")
    try:
        response = client.chat(
            model=OCR_MODEL,
            messages=[{"role": "user", "content": TALIMAT, "images": [jpeg]}],
            options={"temperature": 0, "num_predict": 1500},
            **think_kwargs(),
        )
    except Exception as exc:  # bağlantı, zaman aşımı veya model hatası
        raise OcrError("Qwen raporu okuyamadı. Ollama servisini kontrol edin.") from exc
    return response["message"]["content"].strip()


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """Modal uzun istekleri aynı adrese yönlendirir (303); başka sunucuya ya da düz http'ye gitmeyi reddeder,
    böylece Authorization başlığı ve sayfa başka yere sızmaz."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if new.scheme != "https" or new.netloc != old.netloc:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(request, timeout=None):
    return urllib.request.build_opener(_SameHostRedirect).open(request, timeout=timeout)


def read_with_modal(jpeg):
    """Sayfayı Modal'daki GPU uç noktasına gönderir (TRSM_OCR_MODAL_URL, TRSM_OCR_MODAL_TOKEN).

    Uç nokta ham JPEG baytı ve ``Authorization: Bearer`` başlığı bekler, ``{"metin": ...}`` döner.
    Adres https olmalı; yanıt boyutu ve metin uzunluğu sınırlıdır.
    """
    url = os.getenv("TRSM_OCR_MODAL_URL", "")
    token = os.getenv("TRSM_OCR_MODAL_TOKEN", "")
    if not url or not token:
        raise OcrError("Modal OCR adresi veya anahtarı ayarlı değil.")
    if urllib.parse.urlsplit(url).scheme != "https":
        raise OcrError("Modal OCR adresi https olmalı.")
    request = urllib.request.Request(
        url, data=jpeg, method="POST",
        headers={"Content-Type": "image/jpeg", "Authorization": f"Bearer {token}"},
    )
    try:
        with _open(request, timeout=float(os.getenv("TRSM_OCR_MODAL_TIMEOUT", "600"))) as response:
            body = response.read(MAX_MODAL_RESPONSE_BYTES + 1)
        if len(body) > MAX_MODAL_RESPONSE_BYTES:
            raise OcrError("Modal yanıtı çok büyük.")
        payload = json.loads(body)
        text = payload["metin"]
        if not isinstance(text, str):
            raise TypeError
    except OcrError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError) as exc:
        raise OcrError("Modal raporu okuyamadı.") from exc
    model = payload.get("model")
    label = model.strip()[:64] if isinstance(model, str) and model.strip() else "modal"
    return OcrText(text.strip()[:MAX_OCR_TEXT_CHARS], motor=label)


def read_page(jpeg):
    """Modal ayarlıysa önce onu dener; ulaşılamazsa yerel Ollama'daki Qwen'e döner."""
    if os.getenv("TRSM_OCR_MODAL_URL"):
        try:
            return read_with_modal(jpeg)
        except OcrError as exc:
            log.warning("Modal OCR başarısız, yerel Qwen'e dönülüyor: %s", exc)
    return OcrText(read_with_qwen(jpeg), motor=OCR_MODEL)


class OcrQueue:
    """Tek işçili kuyruk: Qwen aynı anda tek sayfa okur, diğerleri sırada bekler."""

    def __init__(self, reader=read_page, max_waiting=MAX_WAITING, start_worker=True):
        self._reader = reader
        self._max_waiting = max_waiting
        self._start_worker = start_worker
        self._pending = queue.Queue()
        self._jobs = {}
        self._order = []
        self._lock = threading.Lock()
        self._worker = None

    def submit(self, data, owner_id, crop=None):
        jpeg = prepare_image(data, crop)
        with self._lock:
            self._forget_old()
            if len(self._order) >= self._max_waiting:
                raise OcrError("Okuma kuyruğu dolu. Biraz sonra tekrar deneyin.", 429)
            job_id = secrets.token_urlsafe(9)
            self._jobs[job_id] = {"owner": owner_id, "durum": "sirada", "zaman": time.time()}
            self._order.append(job_id)
            self._pending.put((job_id, jpeg))
            if self._start_worker and (self._worker is None or not self._worker.is_alive()):
                self._worker = threading.Thread(target=self._run, name="trsm-ocr", daemon=True)
                self._worker.start()
            return self._public(job_id)

    def status(self, job_id, owner_id):
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job["owner"] != owner_id:
                return None
            return self._public(job_id)

    def run_pending(self):
        """Bekleyen işleri bu iş parçacığında okur (testler için)."""
        while not self._pending.empty():
            self._process(*self._pending.get())

    def _run(self):
        while True:
            self._process(*self._pending.get())

    def _process(self, job_id, jpeg):
        self._update(job_id, durum="okunuyor", baslangic=time.time())
        try:
            raw = self._reader(jpeg)
            text = cut_repetition(raw)
            cleaned = deidentify(text)
            fields = {"dongu_kesildi": True} if len(text) < len(raw.rstrip()) else {}
            motor = getattr(raw, "motor", None)
            if motor:
                fields["motor"] = motor
            self._update(job_id, durum="bitti", metin=cleaned["metin"].strip(), temizlenen=cleaned["temizlenen"], **fields)
        except OcrError as exc:
            self._update(job_id, durum="hata", hata=str(exc))
        except Exception:
            self._update(job_id, durum="hata", hata="Rapor okunamadı.")
        finally:
            with self._lock:
                if job_id in self._order:
                    self._order.remove(job_id)

    def _update(self, job_id, **fields):
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(fields)

    def _public(self, job_id):
        job = self._jobs[job_id]
        result = {"is_id": job_id, "durum": job["durum"], "motor": job.get("motor", OCR_MODEL)}
        if job["durum"] == "sirada":
            result["sira"] = self._order.index(job_id)
        if job["durum"] in ("okunuyor", "bitti", "hata") and "baslangic" in job:
            result["gecen_sn"] = int(time.time() - job["baslangic"])
        if job["durum"] == "bitti":
            result["metin"] = job["metin"]
            result["temizlenen"] = job["temizlenen"]
            if job.get("dongu_kesildi"):
                result["dongu_kesildi"] = True
        if job["durum"] == "hata":
            result["hata"] = job["hata"]
        return result

    def _forget_old(self):
        limit = time.time() - KEEP_SECONDS
        for job_id in [k for k, v in self._jobs.items() if v["zaman"] < limit and k not in self._order]:
            del self._jobs[job_id]
