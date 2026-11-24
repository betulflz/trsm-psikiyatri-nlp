"""Psikord mobil uygulamasının /api/m uç noktaları."""
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from trsm.db import create_schema, get_connection
from trsm.mobile_api import queries
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.ocr import MAX_IMAGE_BYTES, OcrError, OcrQueue, parse_crop
from trsm.mobile_api.audit import log_action, now_iso
from trsm.mobile_api.auth import TOKEN_MAX_AGE_HEMSIRE, issue_token, make_serializer, read_token
from trsm.mobile_api.login_limit import LoginLimiter, client_source
from trsm.mobile_api.patients import create_patient
from trsm.mobile_api.report_record import MAX_ISTEK_BAYT, save_report, validate_pages
from trsm.ocr_rows import suggest_form_code
from trsm.mobile_api.users import authenticate, bump_session, get_user, list_users

CLINICAL_ROLES = ("doktor", "hemsire")
DEFAULT_NOTE_LIMIT = 20
MAX_NOTE_LIMIT = 50
MAX_INT_ARG = 2**63 - 1  # PostgreSQL BIGINT sınırı; üstü 400 olarak reddedilir


def _error(status, code, message):
    return jsonify({"hata": message, "kod": code}), status


def _public(user):
    return {
        "id": user["id"],
        "kullanici_adi": user["kullanici_adi"],
        "ad_soyad": user["ad_soyad"],
        "rol": user["rol"],
        "google_bagli": user["google_sub"] is not None,
    }


def _int_arg(name, default):
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    value = int(raw)  # ValueError çağıranda 400'e çevrilir
    if abs(value) > MAX_INT_ARG:
        raise ValueError("aralık dışı")
    return value


# Türkiye 2016'dan beri sürekli UTC+3. Sunucu (Oracle) UTC'de çalışsa da rapor ve doğum
# tarihleri telefondaki güne göre denetlenir; yoksa 00:00-03:00 arası "bugün" ileri tarih sayılır.
_TURKIYE = timezone(timedelta(hours=3))


def clinic_today(now=None):
    """Kliniğin (Türkiye) bugünkü tarihi."""
    return (now or datetime.now(timezone.utc)).astimezone(_TURKIYE).date()


def create_mobile_blueprint(database_url, secret_key, *, confidence_threshold=90, today=clinic_today,
                            status_extra=lambda: {}, ocr_queue=None, login_limiter=None):
    serializer = make_serializer(secret_key)
    with closing(get_connection(database_url)) as conn:
        create_schema(conn)
    bp = Blueprint("mobile_api", __name__, url_prefix="/api/m")
    ocr_jobs = ocr_queue or OcrQueue()
    limiter = login_limiter or LoginLimiter()

    def connect():
        return closing(get_connection(database_url))

    def requires(*roles):
        def decorator(view):
            @wraps(view)
            def wrapper(*args, **kwargs):
                header = request.headers.get("Authorization", "")
                token = header[len("Bearer "):] if header.startswith("Bearer ") else ""
                parsed = read_token(serializer, token) if token else None
                user = None
                if parsed is not None:
                    user_id, version, issued = parsed
                    with connect() as conn:
                        user = get_user(conn, user_id)
                    if user is not None and (
                        user["oturum_surumu"] != version
                        or (user["rol"] == "hemsire" and time.time() - issued > TOKEN_MAX_AGE_HEMSIRE)
                    ):
                        user = None
                if user is None:
                    return _error(401, "oturum_gecersiz", "Oturum geçersiz ya da süresi doldu.")
                if roles and user["rol"] not in roles:
                    return _error(403, "yetki_yok", "Bu alan rolünüze kapalı.")
                g.mobil_kullanici = user
                return view(*args, **kwargs)
            return wrapper
        return decorator

    @bp.get("/saglik")
    def health():
        return jsonify({"durum": "ok"})

    @bp.post("/giris")
    def login():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            body = {}
        username = str(body.get("kullanici_adi") or "").strip()
        password = str(body.get("sifre") or "")
        if not username or not password:
            return _error(400, "eksik_bilgi", "Kullanıcı adı ve şifre gerekli.")
        if len(username) > 64:
            return _error(400, "eksik_bilgi", "Kullanıcı adı çok uzun.")
        source = client_source()
        if limiter.locked(username, source):
            return _error(429, "giris_kilitli", "Çok fazla hatalı giriş. 10 dakika sonra tekrar deneyin.")
        with connect() as conn:
            user = authenticate(conn, username, password)
        if user is None:
            limiter.failed(username, source)
            return _error(401, "hatali_giris", "Kullanıcı adı ya da şifre hatalı.")
        limiter.succeeded(username, source)
        return jsonify({"token": issue_token(serializer, user["id"], user["oturum_surumu"]), "kullanici": _public(user)})

    @bp.post("/cikis")
    @requires()
    def logout():
        user = g.mobil_kullanici
        with connect() as conn:
            bump_session(conn, user["id"])
            if user["rol"] == "hemsire":
                now = now_iso()
                conn.execute("UPDATE hemsire_erisim SET bitis = %s WHERE hemsire_id = %s AND bitis > %s", (now, user["id"], now))
            log_action(conn, user["id"], "cikis")
            conn.commit()
        return jsonify({"durum": "ok"})

    @bp.get("/ben")
    @requires()
    def me():
        return jsonify(_public(g.mobil_kullanici))

    @bp.get("/ozet")
    @requires(*CLINICAL_ROLES)
    def overview():
        with connect() as conn:
            return jsonify(queries.summary(conn, confidence_threshold))

    @bp.post("/rapor/ocr")
    @requires(*CLINICAL_ROLES)
    def report_ocr():
        request.max_content_length = MAX_IMAGE_BYTES + 64 * 1024
        try:
            photo = request.files.get("foto")
            if photo is None:
                current_app.logger.warning("OCR isteğinde 'foto' dosyası yok (%d form alanı, %d dosya)", len(request.form), len(request.files))
                return _error(400, "foto_gerekli", "Bir rapor fotoğrafı seçin.")
            crop = parse_crop(request.form.get("kirp"))
            return jsonify(ocr_jobs.submit(photo.read(MAX_IMAGE_BYTES + 1), g.mobil_kullanici["id"], crop)), 202
        except RequestEntityTooLarge:
            return _error(413, "foto_buyuk", "Fotoğraf en fazla 12 MB olabilir.")
        except OcrError as exc:
            # Yalnızca neden yazılır; fotoğraf içeriği ve dosya adı kayda girmez.
            current_app.logger.warning("OCR isteği reddedildi (%s): %s", exc.status, exc)
            return _error(exc.status, "ocr_hatasi", str(exc))

    @bp.post("/hastalar")
    @requires(*CLINICAL_ROLES)
    def create_patient_view():
        request.max_content_length = MAX_ISTEK_BAYT
        try:
            body = request.get_json(silent=True)
            with connect() as conn:
                return jsonify(create_patient(conn, body if isinstance(body, dict) else {}, today())), 201
        except RecordError as exc:
            if exc.code == "hasta_var":
                response, status = _error(409, exc.code, str(exc))
                return jsonify({**response.get_json(), "hasta_id": exc.hasta_id}), status
            return _error(400, exc.code, str(exc))
        except RequestEntityTooLarge:
            return _error(413, "istek_buyuk", "Gönderilen bilgi çok büyük.")

    @bp.post("/rapor/tur-onerisi")
    @requires(*CLINICAL_ROLES)
    def type_suggestion():
        request.max_content_length = MAX_ISTEK_BAYT
        try:
            body = request.get_json(silent=True)
            pages = validate_pages(body.get("sayfalar") if isinstance(body, dict) else None)
        except RequestEntityTooLarge:
            return _error(413, "istek_buyuk", "Gönderilen metin çok büyük.")
        except RecordError as exc:
            return _error(400, exc.code, str(exc))
        suggestion = suggest_form_code(pages)
        with connect() as conn:
            row = conn.execute("SELECT ad FROM form_turu WHERE kod = %s", (suggestion["form_kodu"],)).fetchone()
        return jsonify({**suggestion, "form_adi": row[0] if row else None})

    @bp.post("/raporlar")
    @requires(*CLINICAL_ROLES)
    def save_report_view():
        request.max_content_length = MAX_ISTEK_BAYT
        try:
            body = request.get_json(silent=True)
            with connect() as conn:
                # Kaydeden kullanıcı doğrulanmış token'dan gelir, gövdeden asla.
                result = save_report(conn, body if isinstance(body, dict) else {}, g.mobil_kullanici["id"], today())
        except RequestEntityTooLarge:
            return _error(413, "istek_buyuk", "Gönderilen metin çok büyük.")
        except RecordError as exc:
            return _error(400, exc.code, str(exc))
        return jsonify(result), 200 if result["tekrar"] else 201

    @bp.get("/hastalar/<int:patient_id>/belgeler")
    @requires(*CLINICAL_ROLES)
    def patient_documents_view(patient_id):
        if patient_id > MAX_INT_ARG:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        with connect() as conn:
            if conn.execute("SELECT 1 FROM hasta WHERE id = %s", (patient_id,)).fetchone() is None:
                return _error(404, "dosya_yok", "Dosya bulunamadı.")
            return jsonify({"belgeler": queries.patient_documents(conn, patient_id)})

    @bp.get("/belgeler/<int:belge_id>")
    @requires(*CLINICAL_ROLES)
    def document_view(belge_id):
        if belge_id > MAX_INT_ARG:
            return _error(404, "belge_yok", "Belge bulunamadı.")
        with connect() as conn:
            detail = queries.document_detail(conn, belge_id)
        if detail is None:
            return _error(404, "belge_yok", "Belge bulunamadı.")
        return jsonify(detail)

    @bp.get("/rapor/ocr/<is_id>")
    @requires(*CLINICAL_ROLES)
    def report_ocr_status(is_id):
        job = ocr_jobs.status(is_id, g.mobil_kullanici["id"])
        if job is None:
            return _error(404, "is_yok", "Okuma işi bulunamadı. Fotoğrafı yeniden gönderin.")
        return jsonify(job)

    @bp.get("/hastalar")
    @requires(*CLINICAL_ROLES)
    def patients():
        with connect() as conn:
            return jsonify({"hastalar": queries.list_patients(conn, today())})

    @bp.get("/hastalar/<int:patient_id>")
    @requires(*CLINICAL_ROLES)
    def patient(patient_id):
        if patient_id > MAX_INT_ARG:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        with connect() as conn:
            detail = queries.patient_detail(conn, patient_id, today(), confidence_threshold)
        if detail is None:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        return jsonify(detail)

    @bp.get("/hastalar/<int:patient_id>/notlar")
    @requires(*CLINICAL_ROLES)
    def notes(patient_id):
        if patient_id > MAX_INT_ARG:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        try:
            before_id = _int_arg("once", None)
            limit = min(MAX_NOTE_LIMIT, max(1, _int_arg("limit", DEFAULT_NOTE_LIMIT)))
        except ValueError:
            return _error(400, "gecersiz_parametre", "Sayfalama parametreleri sayı olmalı.")
        with connect() as conn:
            if conn.execute("SELECT 1 FROM hasta WHERE id = %s", (patient_id,)).fetchone() is None:
                return _error(404, "dosya_yok", "Dosya bulunamadı.")
            try:
                page = queries.patient_notes(conn, patient_id, confidence_threshold, before_id, limit)
            except ValueError:
                return _error(400, "gecersiz_imlec", "Sayfalama imleci bu dosyaya ait değil.")
        return jsonify(page)

    @bp.get("/sistem")
    @requires("admin")
    def system():
        with connect() as conn:
            status = queries.system_status(conn)
        return jsonify({**status, **status_extra()})

    @bp.get("/kullanicilar")
    @requires("admin")
    def users():
        with connect() as conn:
            return jsonify({"kullanicilar": [_public(u) for u in list_users(conn)]})

    return bp
