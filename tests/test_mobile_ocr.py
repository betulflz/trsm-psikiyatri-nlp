import io
from unittest.mock import MagicMock

import pytest
from flask import Flask
from PIL import Image

from trsm.mobile_api import blueprint, ocr
from trsm.mobile_api.auth import issue_token, make_serializer


def photo(size=(3000, 600)):
    output = io.BytesIO()
    Image.new("RGB", size, "white").save(output, format="PNG")
    return output.getvalue()


def test_prepare_image_shrinks_to_jpeg():
    jpeg = ocr.prepare_image(photo())
    with Image.open(io.BytesIO(jpeg)) as image:
        assert image.format == "JPEG"
        assert max(image.size) == ocr.MAX_SIDE


def test_prepare_image_crops_before_shrinking():
    jpeg = ocr.prepare_image(photo((1000, 2000)), (0.1, 0.5, 0.5, 0.25))
    with Image.open(io.BytesIO(jpeg)) as image:
        assert image.size == (500, 500)


@pytest.mark.parametrize("raw", ['{"x":0,"y":0,"w":0.01,"h":0.5}', '{"x":0.9,"y":0,"w":0.5,"h":0.5}', '{"x":"a"}', "bozuk", '{"x":-0.1,"y":0,"w":0.5,"h":0.5}',
                                 "[1,2,3,4]", '{"x":NaN,"y":0,"w":0.5,"h":0.5}', "[" * 150 + "]" * 150, '{"x":0,"y":0,"w":0.5,"h":' + "9" * 400 + "}"])
def test_invalid_crop_is_rejected(raw):
    with pytest.raises(ocr.OcrError) as raised:
        ocr.parse_crop(raw)
    assert raised.value.status == 400


def test_crop_too_small_in_pixels_is_rejected():
    with pytest.raises(ocr.OcrError) as raised:
        ocr.prepare_image(photo((100, 100)), (0, 0, 0.05, 0.05))
    assert raised.value.status == 400


def test_prompt_does_not_name_the_document_type():
    assert "psikiyatri" not in ocr.TALIMAT.lower()
    assert "[OKUNAMADI]" in ocr.TALIMAT


@pytest.mark.parametrize("data,status", [(b"not a photo", 400), (b"", 413), (b"x" * (ocr.MAX_IMAGE_BYTES + 1), 413)])
def test_invalid_upload(data, status):
    with pytest.raises(ocr.OcrError) as raised:
        ocr.prepare_image(data)
    assert raised.value.status == status


def test_read_with_qwen_sends_image(monkeypatch):
    client = MagicMock()
    client.chat.return_value = {"message": {"content": " Sertralin 50 mg \n"}}
    monkeypatch.setattr(ocr, "get_ollama_client", lambda timeout: client)
    monkeypatch.setenv("TRSM_LLM_THINK", "false")
    assert ocr.read_with_qwen(b"jpeg") == "Sertralin 50 mg"
    kwargs = client.chat.call_args.kwargs
    assert kwargs["messages"][0]["images"] == [b"jpeg"]
    assert kwargs["think"] is False


def test_read_with_qwen_connection_error(monkeypatch):
    client = MagicMock()
    client.chat.side_effect = ConnectionError()
    monkeypatch.setattr(ocr, "get_ollama_client", lambda timeout: client)
    with pytest.raises(ocr.OcrError):
        ocr.read_with_qwen(b"jpeg")


def test_queue_order_and_result():
    jobs = ocr.OcrQueue(reader=lambda jpeg: "okunan metin", start_worker=False)
    first = jobs.submit(photo(), owner_id=1)
    second = jobs.submit(photo(), owner_id=1)
    assert (first["durum"], first["sira"], second["sira"]) == ("sirada", 0, 1)
    jobs.run_pending()
    done = jobs.status(first["is_id"], 1)
    assert done["durum"] == "bitti" and done["metin"] == "okunan metin"


def test_queue_removes_identity_before_storing():
    jobs = ocr.OcrQueue(reader=lambda jpeg: "Ad Soyad: Ayşe Örnek\nTC: 12345678901\nSertralin 50 mg", start_worker=False)
    job = jobs.submit(photo(), owner_id=1)
    jobs.run_pending()
    done = jobs.status(job["is_id"], 1)
    assert "Ayşe" not in done["metin"] and "12345678901" not in done["metin"]
    assert "Sertralin 50 mg" in done["metin"]
    assert done["temizlenen"] == {"ad": 1, "tc": 1}
    assert "Ayşe" not in repr(jobs._jobs)  # ham metin bellekte de kalmaz


def test_queue_cuts_repetition_loop_and_flags_it():
    jobs = ocr.OcrQueue(reader=lambda jpeg: "Lustral 50 mg\n" + "tamam " * 12, start_worker=False)
    job = jobs.submit(photo(), owner_id=1)
    jobs.run_pending()
    done = jobs.status(job["is_id"], 1)
    assert done["metin"] == "Lustral 50 mg\ntamam"
    assert done["dongu_kesildi"] is True


def test_queue_does_not_flag_normal_text():
    jobs = ocr.OcrQueue(reader=lambda jpeg: "okunan metin", start_worker=False)
    job = jobs.submit(photo(), owner_id=1)
    jobs.run_pending()
    assert "dongu_kesildi" not in jobs.status(job["is_id"], 1)


def test_queue_hides_other_users_jobs():
    jobs = ocr.OcrQueue(reader=lambda jpeg: "x", start_worker=False)
    job = jobs.submit(photo(), owner_id=1)
    assert jobs.status(job["is_id"], 2) is None
    assert jobs.status("yok", 1) is None


def test_queue_reports_errors():
    def fail(jpeg):
        raise ocr.OcrError("Qwen kapalı")
    jobs = ocr.OcrQueue(reader=fail, start_worker=False)
    job = jobs.submit(photo(), owner_id=1)
    jobs.run_pending()
    assert jobs.status(job["is_id"], 1)["hata"] == "Qwen kapalı"


def test_queue_limit():
    jobs = ocr.OcrQueue(reader=lambda jpeg: "x", max_waiting=1, start_worker=False)
    jobs.submit(photo(), owner_id=1)
    with pytest.raises(ocr.OcrError) as raised:
        jobs.submit(photo(), owner_id=1)
    assert raised.value.status == 429


@pytest.fixture
def jobs():
    return ocr.OcrQueue(reader=lambda jpeg: "Rapor", start_worker=False)


@pytest.fixture
def api(monkeypatch, jobs):
    # OCR veri tabanına yazmaz; yalnızca oturum/rol doğrulaması için bağlantı kullanır.
    monkeypatch.setattr(blueprint, "get_connection", lambda _: MagicMock())
    monkeypatch.setattr(blueprint, "create_schema", lambda _: None)
    monkeypatch.setattr(blueprint, "get_user", lambda _, uid: {"id": uid, "rol": "admin" if uid == 2 else "doktor", "oturum_surumu": 0, "durum": "aktif"})
    app = Flask(__name__)
    app.register_blueprint(blueprint.create_mobile_blueprint("fake", "secret", ocr_queue=jobs))
    return app.test_client()


def headers(uid=1):
    return {"Authorization": "Bearer " + issue_token(make_serializer("secret"), uid, 0)}


def test_endpoint_auth_and_validation(api):
    assert api.post("/api/m/rapor/ocr").status_code == 401
    assert api.post("/api/m/rapor/ocr", headers=headers(2)).status_code == 403
    assert api.post("/api/m/rapor/ocr", headers=headers()).status_code == 400
    response = api.post("/api/m/rapor/ocr", headers=headers(), data={"foto": (io.BytesIO(b"invalid"), "x.jpg")})
    assert response.status_code == 400
    assert response.json["kod"] == "ocr_hatasi"


def test_endpoint_submit_then_poll(api, jobs):
    response = api.post("/api/m/rapor/ocr", headers=headers(), data={"foto": (io.BytesIO(photo()), "x.png")})
    assert response.status_code == 202
    job_id = response.json["is_id"]
    assert api.get(f"/api/m/rapor/ocr/{job_id}", headers=headers()).json["durum"] == "sirada"
    jobs.run_pending()
    assert api.get(f"/api/m/rapor/ocr/{job_id}", headers=headers()).json["metin"] == "Rapor"
    assert api.get(f"/api/m/rapor/ocr/{job_id}", headers=headers(3)).status_code == 404


def test_endpoint_accepts_crop(api, jobs):
    response = api.post("/api/m/rapor/ocr", headers=headers(),
                        data={"foto": (io.BytesIO(photo()), "x.png"), "kirp": '{"x":0,"y":0,"w":0.5,"h":0.5}'})
    assert response.status_code == 202
    bad = api.post("/api/m/rapor/ocr", headers=headers(), data={"foto": (io.BytesIO(photo()), "x.png"), "kirp": "bozuk"})
    assert bad.status_code == 400


def test_request_size_limit(api):
    response = api.post("/api/m/rapor/ocr", headers=headers(), data={"foto": (io.BytesIO(b"x" * (ocr.MAX_IMAGE_BYTES + 70_000)), "x.jpg")})
    assert response.status_code == 413
    assert response.is_json


def _fake_urlopen(payload=None, error=None):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return payload

    def urlopen(request, timeout):
        if error:
            raise error
        urlopen.request, urlopen.timeout = request, timeout
        return Response()

    return urlopen


def test_read_with_modal_sends_jpeg_and_token(monkeypatch):
    monkeypatch.setenv("TRSM_OCR_MODAL_URL", "https://modal.example/oku")
    monkeypatch.setenv("TRSM_OCR_MODAL_TOKEN", "gizli")
    fake = _fake_urlopen(b'{"metin": " Lustral 50 mg ", "model": "2b"}')
    monkeypatch.setattr(ocr.urllib.request, "urlopen", fake)
    text = ocr.read_with_modal(b"jpeg")
    assert text == "Lustral 50 mg" and text.motor == "2b"
    assert fake.request.data == b"jpeg"
    assert fake.request.get_header("Authorization") == "Bearer gizli"


def test_read_with_modal_requires_settings(monkeypatch):
    monkeypatch.delenv("TRSM_OCR_MODAL_URL", raising=False)
    with pytest.raises(ocr.OcrError):
        ocr.read_with_modal(b"jpeg")


@pytest.mark.parametrize("payload", [b"bozuk", b'{"x": 1}', b'{"metin": 5}'])
def test_read_with_modal_rejects_bad_response(monkeypatch, payload):
    monkeypatch.setenv("TRSM_OCR_MODAL_URL", "https://modal.example/oku")
    monkeypatch.setenv("TRSM_OCR_MODAL_TOKEN", "gizli")
    monkeypatch.setattr(ocr.urllib.request, "urlopen", _fake_urlopen(payload))
    with pytest.raises(ocr.OcrError):
        ocr.read_with_modal(b"jpeg")


def test_read_page_falls_back_to_local_qwen(monkeypatch):
    monkeypatch.setenv("TRSM_OCR_MODAL_URL", "https://modal.example/oku")
    monkeypatch.setenv("TRSM_OCR_MODAL_TOKEN", "gizli")
    monkeypatch.setattr(ocr.urllib.request, "urlopen", _fake_urlopen(error=OSError("kapalı")))
    monkeypatch.setattr(ocr, "read_with_qwen", lambda jpeg: "yerel metin")
    text = ocr.read_page(b"jpeg")
    assert text == "yerel metin" and text.motor == ocr.OCR_MODEL


def test_read_page_without_modal_uses_local_qwen(monkeypatch):
    monkeypatch.delenv("TRSM_OCR_MODAL_URL", raising=False)
    monkeypatch.setattr(ocr, "read_with_qwen", lambda jpeg: "yerel metin")
    assert ocr.read_page(b"jpeg") == "yerel metin"


def test_job_reports_engine_that_read_the_page():
    jobs = ocr.OcrQueue(reader=lambda jpeg: ocr.OcrText("Rapor", motor="modal-2b"), start_worker=False)
    job = jobs.submit(photo(), owner_id=1)
    jobs.run_pending()
    assert jobs.status(job["is_id"], 1)["motor"] == "modal-2b"
