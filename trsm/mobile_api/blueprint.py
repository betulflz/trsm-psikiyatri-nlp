"""Psikord mobil uygulamasının /api/m uç noktaları."""
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from urllib.parse import urlencode

from flask import Blueprint, Response, current_app, g, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from psycopg import errors as pg_errors

from trsm.db import create_schema, get_connection
from trsm.mobile_api import queries
from trsm.mobile_api.appointment_file import (
    MAX_BYTES as APPOINTMENT_MAX_BYTES, AppointmentFileError, fold_doctor_name, parse_appointment_file,
    template_csv, template_xlsx,
)
from trsm.mobile_api.assignment import (
    apply_appointment, assign, can_view_patient, current_doctor, doctor_name, own_patient_ids, store_appointments, unassigned_patient_ids,
)
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.nurse_access import (
    SearchLimiter, accessible_patient_ids, close_all, find_exact, grant, mask_display_name,
)
from trsm.mobile_api.ocr import MAX_IMAGE_BYTES, OcrError, OcrQueue, parse_crop
from trsm.mobile_api.audit import log_action, now_iso
from trsm.mobile_api.auth import TOKEN_MAX_AGE_HEMSIRE, issue_token, make_serializer, read_token
from trsm.mobile_api.login_limit import LoginLimiter, client_source
from trsm.mobile_api.patients import create_patient
from trsm.mobile_api.report_record import MAX_ISTEK_BAYT, save_report, validate_pages
from trsm.mobile_api import google_flow, inbox
from trsm.mobile_api.google_oauth import GoogleError
from trsm.ocr_rows import suggest_form_code
from trsm.mobile_api.users import (
    authenticate, bump_session, decide, get_user, list_pending, list_users, set_password, set_role, set_status,
    sifre_gecerli, MIN_SIFRE,
)

CLINICAL_ROLES = ("doktor", "hemsire")
MAX_RANDEVU_ADI = 120
DEFAULT_NOTE_LIMIT = 20
MAX_NOTE_LIMIT = 50
MAX_INT_ARG = 2**63 - 1  # PostgreSQL BIGINT sınırı; üstü 400 olarak reddedilir


_STALE_CALLBACK = "Bağlantı geçersiz ya da süresi doldu. Uygulamaya dönüp yeniden deneyin."


def _error(status, code, message):
    return jsonify({"hata": message, "kod": code}), status


def _public(user):
    return {
        "id": user["id"],
        "kullanici_adi": user["kullanici_adi"],
        "ad_soyad": user["ad_soyad"],
        "rol": user["rol"],
        "google_bagli": user["google_sub"] is not None,
        "google_eposta": user["google_eposta"],
        "durum": user["durum"],
        "randevu_adi": user["randevu_adi"],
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
                            status_extra=lambda: {}, ocr_queue=None, login_limiter=None, search_limiter=None,
                            google_client=None, google_expo_hosts=()):
    serializer = make_serializer(secret_key)
    with closing(get_connection(database_url)) as conn:
        create_schema(conn)
    bp = Blueprint("mobile_api", __name__, url_prefix="/api/m")
    ocr_jobs = ocr_queue or OcrQueue()
    limiter = login_limiter or LoginLimiter()
    finder_limit = search_limiter or SearchLimiter()
    # Google uç noktaları yalnız adrese göre sınırlanır; ortak anahtar herkesi kilitler ya da /giris ile çakışırdı.
    google_redeem_limit = LoginLimiter()
    google_start_limit = LoginLimiter(max_failures=20, max_per_user=40)

    def connect():
        return closing(get_connection(database_url))

    def session_user():
        """Geçerli Bearer oturumunun kullanıcısı; geçersizse (ya da hesap aktif değilse) None."""
        header = request.headers.get("Authorization", "")
        token = header[len("Bearer "):] if header.startswith("Bearer ") else ""
        parsed = read_token(serializer, token) if token else None
        if parsed is None:
            return None
        user_id, version, issued = parsed
        with connect() as conn:
            user = get_user(conn, user_id)
        if user is None or user["durum"] != "aktif" or user["oturum_surumu"] != version:
            return None
        if user["rol"] == "hemsire" and time.time() - issued > TOKEN_MAX_AGE_HEMSIRE:
            return None
        return user

    def requires(*roles):
        def decorator(view):
            @wraps(view)
            def wrapper(*args, **kwargs):
                user = session_user()
                if user is None:
                    return _error(401, "oturum_gecersiz", "Oturum geçersiz ya da süresi doldu.")
                if roles and user["rol"] not in roles:
                    return _error(403, "yetki_yok", "Bu alan rolünüze kapalı.")
                g.mobil_kullanici = user
                return view(*args, **kwargs)
            return wrapper
        return decorator

    def close_nurse_access(conn, user):
        if user["rol"] == "hemsire":
            close_all(conn, user["id"], datetime.now(timezone.utc))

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

    def google_disabled():
        return _error(503, "google_kapali", "Google ile giriş bu sunucuda kapalı.")

    def _return_to(url, sonuc, kod=None):
        params = {"sonuc": sonuc}
        if kod:
            params["kod"] = kod
        response = Response(status=302)
        response.headers["Location"] = url + ("&" if "?" in url else "?") + urlencode(params)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @bp.post("/google/baslat")
    def google_start():
        if google_client is None:
            return google_disabled()
        source = client_source()
        if google_start_limit.locked(source, source):
            return _error(429, "cok_fazla_deneme", "Çok fazla deneme. Biraz sonra tekrar deneyin.")
        google_start_limit.failed(source, source)  # her başlatma bir deneme sayılır
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return _error(400, "eksik_bilgi", "İstek gövdesi geçersiz.")
        amac = body.get("amac")
        user = None
        if amac == "bagla":
            user = session_user()
            if user is None:
                return _error(401, "oturum_gecersiz", "Oturum geçersiz ya da süresi doldu.")
        try:
            with connect() as conn:
                started = google_flow.start(
                    conn, amac, body.get("geri_donus"),
                    ad_soyad=body.get("ad_soyad") if isinstance(body.get("ad_soyad"), str) else None,
                    rol_talebi=body.get("rol_talebi"), kullanici_id=user["id"] if user else None,
                    expo_hosts=google_expo_hosts,
                )
        except ValueError as exc:
            return _error(400, "eksik_bilgi", str(exc))
        return jsonify({
            "url": google_client.authorization_url(started["state"], started["challenge"]),
            "istemci_gizli": started["istemci_gizli"],
        })

    @bp.get("/google/geri")
    def google_callback():
        if google_client is None:
            return "Google ile giriş kapalı.", 503
        state = request.args.get("state", "")
        code = request.args.get("code", "")
        with connect() as conn:
            pending = google_flow.lookup(conn, state)
            if pending is None:
                return _STALE_CALLBACK, 400
            if request.args.get("error") or not code:
                failed = google_flow.fail(conn, state, "iptal" if request.args.get("error") == "access_denied" else "hata")
                return _return_to(failed["geri_donus"], failed["sonuc"]) if failed else (_STALE_CALLBACK, 400)
            try:
                identity = google_client.exchange(code, pending["verifier"])
            except GoogleError as exc:
                sonuc = "alan_izinsiz" if exc.kod in ("alan_izinsiz", "eposta_dogrulanmamis") else "hata"
                failed = google_flow.fail(conn, state, sonuc)
                return _return_to(failed["geri_donus"], failed["sonuc"]) if failed else (_STALE_CALLBACK, 400)
            try:
                done = google_flow.complete(conn, state, identity)
            except ValueError:
                return _STALE_CALLBACK, 400
        return _return_to(done["geri_donus"], done["sonuc"], done["kod"])

    @bp.post("/google/degistir")
    def google_redeem():
        if google_client is None:
            return google_disabled()
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        kod, secret = body.get("kod"), body.get("istemci_gizli")
        if not all(isinstance(v, str) and 0 < len(v) <= 200 for v in (kod, secret)):
            return _error(400, "eksik_bilgi", "Kod ve istemci gizlisi gerekli.")
        source = client_source()
        if google_redeem_limit.locked(source, source):
            return _error(429, "giris_kilitli", "Çok fazla hatalı deneme. 10 dakika sonra tekrar deneyin.")
        session = session_user()
        with connect() as conn:
            redeemed = google_flow.redeem(conn, kod, secret, session_user_id=session["id"] if session else None)
        if redeemed is None:
            google_redeem_limit.failed(source, source)
            return _error(401, "kod_gecersiz", "Giriş kodu geçersiz ya da süresi doldu.")
        google_redeem_limit.succeeded(source, source)
        user = redeemed["kullanici"]
        if redeemed["amac"] == "bagla":
            return jsonify({"baglandi": True, "kullanici": _public(user)})
        return jsonify({"token": issue_token(serializer, user["id"], user["oturum_surumu"]), "kullanici": _public(user)})

    @bp.post("/cikis")
    @requires()
    def logout():
        user = g.mobil_kullanici
        with connect() as conn:
            bump_session(conn, user["id"])
            close_nurse_access(conn, user)
            log_action(conn, user["id"], "cikis")
            conn.commit()
        return jsonify({"durum": "ok"})

    @bp.get("/ben")
    @requires()
    def me():
        return jsonify(_public(g.mobil_kullanici))

    @bp.get("/ozet")
    @requires("doktor")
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
                created = create_patient(conn, body if isinstance(body, dict) else {}, today(), actor=g.mobil_kullanici)
                return jsonify(created), 201
        except RecordError as exc:
            if exc.code == "hasta_var":
                response, status = _error(409, exc.code, str(exc))
                return jsonify({**response.get_json(), "hasta_id": exc.hasta_id, **exc.extra}), status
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
                result, status = inbox.submit(conn, body if isinstance(body, dict) else {}, g.mobil_kullanici, today())
        except RequestEntityTooLarge:
            return _error(413, "istek_buyuk", "Gönderilen metin çok büyük.")
        except RecordError as exc:
            status = 403 if exc.code == "erisim_yok" else 409 if exc.code == "zaten_karar_verildi" else 400
            return _error(status, exc.code, str(exc))
        if isinstance(result, tuple):
            return jsonify(result[0]), result[1]
        return jsonify(result), status

    @bp.get("/gelen-kutusu")
    @requires("doktor")
    def inbox_list_view():
        with connect() as conn:
            return jsonify({"raporlar": inbox.list_for_doctor(conn, g.mobil_kullanici["id"])})

    @bp.get("/gelen-kutusu/<int:pending_id>")
    @requires("doktor")
    def inbox_get_view(pending_id):
        with connect() as conn:
            item = inbox.get_for_doctor(conn, g.mobil_kullanici["id"], pending_id)
        return jsonify(item) if item else _error(404, "rapor_yok", "Rapor bulunamadı.")

    @bp.post("/gelen-kutusu/<int:pending_id>/onayla")
    @requires("doktor")
    def inbox_approve_view(pending_id):
        try:
            with connect() as conn:
                result = inbox.approve(conn, g.mobil_kullanici, pending_id, request.get_json(silent=True) or {}, today())
        except RecordError as exc:
            return _error(409 if exc.code == "zaten_karar_verildi" else 400, exc.code, str(exc))
        return (jsonify(result), 201) if result else _error(404, "rapor_yok", "Rapor bulunamadı.")

    @bp.post("/gelen-kutusu/<int:pending_id>/reddet")
    @requires("doktor")
    def inbox_reject_view(pending_id):
        try:
            with connect() as conn:
                result = inbox.reject(conn, g.mobil_kullanici, pending_id)
        except RecordError as exc:
            return _error(409, exc.code, str(exc))
        return jsonify({"durum": "reddedildi"}) if result else _error(404, "rapor_yok", "Rapor bulunamadı.")

    @bp.get("/gonderdiklerim")
    @requires("hemsire")
    def sent_reports_view():
        with connect() as conn:
            items = inbox.list_sent(conn, g.mobil_kullanici["id"], datetime.now(timezone.utc))
        return jsonify({"raporlar": items})

    @bp.get("/hastalar/<int:patient_id>/belgeler")
    @requires("doktor")
    def patient_documents_view(patient_id):
        if patient_id > MAX_INT_ARG:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        with connect() as conn:
            if not can_view_patient(conn, g.mobil_kullanici, patient_id):
                return _error(404, "dosya_yok", "Dosya bulunamadı.")
            return jsonify({"belgeler": queries.patient_documents(conn, patient_id)})

    @bp.get("/belgeler/<int:belge_id>")
    @requires("doktor")
    def document_view(belge_id):
        if belge_id > MAX_INT_ARG:
            return _error(404, "belge_yok", "Belge bulunamadı.")
        with connect() as conn:
            owner = conn.execute("SELECT hasta_id FROM belge WHERE id = %s", (belge_id,)).fetchone()
            if owner is None or not can_view_patient(conn, g.mobil_kullanici, owner[0]):
                return _error(404, "belge_yok", "Belge bulunamadı.")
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
        user = g.mobil_kullanici
        with connect() as conn:
            if user["rol"] == "doktor":
                return jsonify({"hastalar": queries.list_patients(conn, today(), only_ids=own_patient_ids(conn, user["id"]))})
            # Hemşire: yalnız erişim penceresindeki hastalar; gizli ad, klinik alan yok.
            window = set(accessible_patient_ids(conn, user["id"], datetime.now(timezone.utc)))
            listed = queries.list_patients(conn, today(), only_ids=window)
        return jsonify({"hastalar": [
            {"id": p["id"], "ad": mask_display_name(p["ad"]), "cinsiyet": p["cinsiyet"], "yas": p["yas"]} for p in listed
        ]})

    @bp.post("/hastalar/bul")
    @requires("hemsire")
    def find_patient():
        user = g.mobil_kullanici
        if not finder_limit.allow(user["id"], time.monotonic()):
            return _error(429, "arama_siniri", "Çok fazla arama yaptınız. Birkaç dakika sonra tekrar deneyin.")
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        name = body.get("ad_soyad") if isinstance(body.get("ad_soyad"), str) else ""
        raw = body.get("dogum_tarihi")
        try:
            birth = date.fromisoformat(raw) if isinstance(raw, str) else None
        except ValueError:
            birth = None
        with connect() as conn:
            hasta_id = find_exact(conn, name, birth) if birth is not None else None
            # Aranan ad iz kaydına yazılmaz; yalnız sonuç.
            log_action(conn, user["id"], "hasta_bul", hasta_id, {"bulundu": hasta_id is not None})
            if hasta_id is None:
                conn.commit()
                return jsonify({"bulundu": False})
            grant(conn, user["id"], hasta_id, "tam_eslesme", datetime.now(timezone.utc))
            doktor_id = apply_appointment(conn, hasta_id, user, today())
            ad_soyad, dosya_adi, cinsiyet, dogum = conn.execute(
                "SELECT ad_soyad, dosya_adi, cinsiyet, dogum_tarihi FROM hasta WHERE id = %s", (hasta_id,)
            ).fetchone()
            conn.commit()
            return jsonify({"bulundu": True, "hasta": {
                "id": hasta_id, "ad": mask_display_name(ad_soyad or dosya_adi), "cinsiyet": cinsiyet,
                "yas": queries.compute_age(queries.parse_birth_date(dogum), today()), "doktor": doctor_name(conn, doktor_id),
            }})

    @bp.get("/hastalar/<int:patient_id>")
    @requires("doktor")
    def patient(patient_id):
        if patient_id > MAX_INT_ARG:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        with connect() as conn:
            if not can_view_patient(conn, g.mobil_kullanici, patient_id):
                return _error(404, "dosya_yok", "Dosya bulunamadı.")
            detail = queries.patient_detail(conn, patient_id, today(), confidence_threshold)
        if detail is None:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        return jsonify(detail)

    @bp.get("/hastalar/<int:patient_id>/notlar")
    @requires("doktor")
    def notes(patient_id):
        if patient_id > MAX_INT_ARG:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        try:
            before_id = _int_arg("once", None)
            limit = min(MAX_NOTE_LIMIT, max(1, _int_arg("limit", DEFAULT_NOTE_LIMIT)))
        except ValueError:
            return _error(400, "gecersiz_parametre", "Sayfalama parametreleri sayı olmalı.")
        with connect() as conn:
            if not can_view_patient(conn, g.mobil_kullanici, patient_id):
                return _error(404, "dosya_yok", "Dosya bulunamadı.")
            try:
                page = queries.patient_notes(conn, patient_id, confidence_threshold, before_id, limit)
            except ValueError:
                return _error(400, "gecersiz_imlec", "Sayfalama imleci bu dosyaya ait değil.")
        return jsonify(page)

    @bp.post("/randevular")
    @requires("admin")
    def upload_appointments():
        request.max_content_length = APPOINTMENT_MAX_BYTES + 64 * 1024
        try:
            upload = request.files.get("dosya")
            if upload is None:
                return _error(400, "dosya_gerekli", "Bir randevu dosyası seçin.")
            parsed = parse_appointment_file(upload.read(APPOINTMENT_MAX_BYTES + 1), upload.filename or "")
            with connect() as conn:
                result = store_appointments(conn, parsed, g.mobil_kullanici["id"], today())
                conn.commit()
            return jsonify(result)
        except RequestEntityTooLarge:
            return _error(413, "dosya_buyuk", "Dosya en fazla 5 MB olabilir.")
        except AppointmentFileError as exc:
            # Yalnız kod ve tanınan başlık etiketleri döner; hücre değerleri yanıta ve günlüğe girmez.
            response, status = _error(413 if exc.code == "dosya_buyuk" else 400, exc.code, str(exc))
            extra = {"adaylar": exc.adaylar, "eksik": exc.eksik} if exc.code == "baslik_bulunamadi" else {}
            return jsonify({**response.get_json(), **extra}), status

    @bp.get("/randevular/sablon")
    @requires("admin")
    def appointment_template():
        kind = request.args.get("bicim", "csv")
        if kind == "csv":
            data, mimetype = template_csv(), "text/csv; charset=utf-8"
        elif kind == "xlsx":
            data, mimetype = template_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            return _error(400, "bicim_gecersiz", "Biçim csv ya da xlsx olmalı.")
        return Response(data, mimetype=mimetype, headers={"Content-Disposition": f"attachment; filename=randevu_sablonu.{kind}"})

    @bp.get("/atanmamis")
    @requires("admin")
    def unassigned_patients():
        with connect() as conn:
            patients = []
            for hasta_id in unassigned_patient_ids(conn, datetime.now(timezone.utc)):
                ad_soyad, dosya_adi, dogum = conn.execute(
                    "SELECT ad_soyad, dosya_adi, dogum_tarihi FROM hasta WHERE id = %s", (hasta_id,)
                ).fetchone()
                birth = queries.parse_birth_date(dogum)
                pending = conn.execute(
                    "SELECT count(*) FROM bekleyen_rapor WHERE hasta_id = %s AND durum = 'bekliyor'", (hasta_id,)
                ).fetchone()[0]
                patients.append({
                    "id": hasta_id, "ad": ad_soyad or dosya_adi, "dogum_tarihi": birth.isoformat() if birth else None,
                    "bekleyen_rapor": pending,
                })
        return jsonify({"hastalar": patients})

    @bp.get("/doktorlar")
    @requires("doktor", "admin")
    def doctors():
        with connect() as conn:
            rows = conn.execute("SELECT id, ad_soyad FROM kullanici WHERE rol = 'doktor' AND durum = 'aktif' ORDER BY ad_soyad, id").fetchall()
        return jsonify({"doktorlar": [{"id": r[0], "ad_soyad": r[1]} for r in rows]})

    @bp.put("/hastalar/<int:patient_id>/doktor")
    @requires("doktor", "admin")
    def change_doctor(patient_id):
        user = g.mobil_kullanici
        body = request.get_json(silent=True)
        target = body.get("doktor_id") if isinstance(body, dict) else None
        if patient_id > MAX_INT_ARG:
            return _error(404, "dosya_yok", "Dosya bulunamadı.")
        if not isinstance(target, int) or isinstance(target, bool) or not 0 < target <= MAX_INT_ARG:
            return _error(400, "doktor_gecersiz", "Geçerli bir doktor seçin.")
        with connect() as conn:
            exists = conn.execute("SELECT 1 FROM hasta WHERE id = %s", (patient_id,)).fetchone() is not None
            if not exists or (user["rol"] == "doktor" and not can_view_patient(conn, user, patient_id)):
                return _error(404, "dosya_yok", "Dosya bulunamadı.")
            try:
                assign(conn, patient_id, target, "degistirildi" if user["rol"] == "doktor" else "admin_atadi", user["id"])
            except RecordError as exc:
                conn.rollback()
                return _error(400, exc.code, str(exc))
            conn.commit()
            return jsonify({"hasta_id": patient_id, "doktor_id": target, "doktor_adi": doctor_name(conn, target)})

    @bp.put("/kullanicilar/<int:user_id>/randevu-adi")
    @requires("admin")
    def set_appointment_name(user_id):
        body = request.get_json(silent=True)
        value = body.get("randevu_adi") if isinstance(body, dict) else None
        if value is not None:
            value = " ".join(value.split()) if isinstance(value, str) else ""
            if not fold_doctor_name(value) or len(value) > MAX_RANDEVU_ADI:
                return _error(400, "randevu_adi_gecersiz", "Randevu listesindeki doktor adını girin (unvan dışında en az bir kelime).")
        with connect() as conn:
            target = get_user(conn, user_id) if user_id <= MAX_INT_ARG else None
            if target is None:
                return _error(404, "kullanici_yok", "Kullanıcı bulunamadı.")
            if target["rol"] != "doktor":
                return _error(400, "doktor_gecersiz", "Randevu adı yalnız doktor hesaplarına girilir.")
            if value is not None:
                folded = fold_doctor_name(value)
                for other_id, other in conn.execute("SELECT id, randevu_adi FROM kullanici WHERE rol = 'doktor' AND randevu_adi IS NOT NULL"):
                    if other_id != user_id and fold_doctor_name(other) == folded:
                        return _error(409, "randevu_adi_var", "Bu randevu adı başka bir doktorda kayıtlı.")
            try:
                conn.execute("UPDATE kullanici SET randevu_adi = %s WHERE id = %s", (value, user_id))
                conn.commit()
            except pg_errors.UniqueViolation:
                conn.rollback()
                return _error(409, "randevu_adi_var", "Bu randevu adı başka bir doktorda kayıtlı.")
            return jsonify(_public(get_user(conn, user_id)))

    @bp.post("/kullanicilar/<int:user_id>/oturumu-kapat")
    @requires("admin")
    def end_sessions(user_id):
        with connect() as conn:
            target = get_user(conn, user_id) if user_id <= MAX_INT_ARG else None
            if target is None:
                return _error(404, "kullanici_yok", "Kullanıcı bulunamadı.")
            bump_session(conn, user_id)
            close_nurse_access(conn, target)
            log_action(conn, g.mobil_kullanici["id"], "oturum_kapatildi", ayrinti={"hedef": user_id})
            conn.commit()
        return jsonify({"durum": "ok"})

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
            all_users = list_users(conn)
            pending = len(list_pending(conn))
        return jsonify({"kullanicilar": [_admin_view(u) for u in all_users], "bekleyen_sayisi": pending})

    def _admin_view(user):
        return {**_public(user), "rol_talebi": user["rol_talebi"], "olusturma_zamani": user["olusturma_zamani"]}

    def _decide_user(user_id, approve, rol=None):
        admin = g.mobil_kullanici
        with connect() as conn:
            if user_id > MAX_INT_ARG or get_user(conn, user_id) is None:
                return _error(404, "kullanici_yok", "Kullanıcı bulunamadı.")
            try:
                updated = decide(conn, user_id, admin["id"], approve, rol=rol)
            except ValueError:
                conn.rollback()
                return _error(400, "rol_gecersiz", "Geçerli bir rol seçin.")
            if updated is None:
                return _error(409, "durum_uygun_degil", "Bu hesap onay beklemiyor.")
            log_action(conn, admin["id"], "kullanici_onayladi" if approve else "kullanici_reddetti",
                       ayrinti={"kullanici_id": user_id, "rol": updated["rol"] if approve else None})
            conn.commit()
        return jsonify(_admin_view(updated))

    @bp.post("/kullanicilar/<int:user_id>/onayla")
    @requires("admin")
    def approve_user(user_id):
        body = request.get_json(silent=True)
        rol = body.get("rol") if isinstance(body, dict) else None
        if rol is not None and rol not in ("doktor", "hemsire", "admin"):
            return _error(400, "rol_gecersiz", "Geçerli bir rol seçin.")
        return _decide_user(user_id, True, rol)

    @bp.post("/kullanicilar/<int:user_id>/reddet")
    @requires("admin")
    def reject_user(user_id):
        return _decide_user(user_id, False)

    @bp.post("/sifre-degistir")
    @requires()
    def change_password():
        """Kendi şifresini değiştirir: eski şifre sorulur, bütün eski oturumlar düşer, yeni token döner."""
        user = g.mobil_kullanici
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        eski, yeni = body.get("eski_sifre"), body.get("yeni_sifre")
        if not isinstance(eski, str) or not eski or not sifre_gecerli(yeni):
            return _error(400, "sifre_gecersiz", f"Yeni şifre en az {MIN_SIFRE} karakter olmalı.")
        source = client_source()
        if limiter.locked(user["kullanici_adi"], source):
            return _error(429, "giris_kilitli", "Çok fazla hatalı deneme. 10 dakika sonra tekrar deneyin.")
        with connect() as conn:
            if authenticate(conn, user["kullanici_adi"], eski) is None:
                limiter.failed(user["kullanici_adi"], source)
                return _error(400, "eski_sifre_hatali", "Mevcut şifre hatalı.")  # 401 olmaz: istemci 401'de oturumu kapatır
            if eski == yeni:
                return _error(400, "sifre_ayni", "Yeni şifre eskisinden farklı olmalı.")
            set_password(conn, user["id"], yeni)
            log_action(conn, user["id"], "sifre_degistirdi")
            conn.commit()
            fresh = get_user(conn, user["id"])
        return jsonify({"token": issue_token(serializer, fresh["id"], fresh["oturum_surumu"]), "kullanici": _public(fresh)})

    @bp.post("/kullanicilar/<int:user_id>/sifre-sifirla")
    @requires("admin")
    def reset_password(user_id):
        """Şifremi unuttum çözümü: yönetici geçici şifre belirler; kullanıcının oturumları düşer."""
        body = request.get_json(silent=True)
        yeni = body.get("yeni_sifre") if isinstance(body, dict) else None
        if not sifre_gecerli(yeni):
            return _error(400, "sifre_gecersiz", f"Şifre en az {MIN_SIFRE} karakter olmalı.")
        with connect() as conn:
            target = get_user(conn, user_id) if user_id <= MAX_INT_ARG else None
            if target is None:
                return _error(404, "kullanici_yok", "Kullanıcı bulunamadı.")
            if target["durum"] == "bekliyor":
                return _error(409, "durum_uygun_degil", "Önce hesabı onaylayın.")
            set_password(conn, user_id, yeni)
            close_nurse_access(conn, target)
            log_action(conn, g.mobil_kullanici["id"], "sifre_sifirlandi", ayrinti={"hedef": user_id})
            conn.commit()
        return jsonify({"durum": "ok"})

    @bp.post("/kullanicilar/<int:user_id>/rol")
    @requires("admin")
    def change_role(user_id):
        body = request.get_json(silent=True)
        rol = body.get("rol") if isinstance(body, dict) else None
        if rol not in ("doktor", "hemsire", "admin"):
            return _error(400, "rol_gecersiz", "Geçerli bir rol seçin.")
        admin = g.mobil_kullanici
        with connect() as conn:
            target = get_user(conn, user_id) if user_id <= MAX_INT_ARG else None
            if target is None:
                return _error(404, "kullanici_yok", "Kullanıcı bulunamadı.")
            if target["id"] == admin["id"]:
                return _error(409, "kendi_hesabi", "Kendi rolünüzü değiştiremezsiniz.")
            if target["durum"] not in ("aktif", "kapali"):
                return _error(409, "durum_uygun_degil", "Bekleyen ya da reddedilen hesabın rolü onayda seçilir.")
            if target["rol"] == rol:
                return jsonify(_admin_view(target))
            if target["rol"] == "doktor" and own_patient_ids(conn, user_id):
                return _error(409, "hastalari_var", "Doktorun hastaları var; önce hastaları başka doktora devredin.")
            set_role(conn, user_id, rol)
            bump_session(conn, user_id)
            close_nurse_access(conn, target)
            log_action(conn, admin["id"], "rol_degistirdi", ayrinti={"hedef": user_id, "eski": target["rol"], "yeni": rol})
            conn.commit()
            updated = get_user(conn, user_id)
        return jsonify(_admin_view(updated))

    @bp.post("/kullanicilar/<int:user_id>/durum")
    @requires("admin")
    def change_status(user_id):
        """Hesabı kapat/yeniden aç ya da reddedilen başvuruyu beklemeye geri al."""
        body = request.get_json(silent=True)
        yeni = body.get("durum") if isinstance(body, dict) else None
        if yeni not in ("aktif", "bekliyor", "kapali"):
            return _error(400, "durum_gecersiz", "Geçerli bir durum seçin.")
        admin = g.mobil_kullanici
        with connect() as conn:
            target = get_user(conn, user_id) if user_id <= MAX_INT_ARG else None
            if target is None:
                return _error(404, "kullanici_yok", "Kullanıcı bulunamadı.")
            if target["id"] == admin["id"]:
                return _error(409, "kendi_hesabi", "Kendi hesabınızı kapatamazsınız.")
            updated = set_status(conn, user_id, yeni)
            if updated is None:
                return _error(409, "durum_uygun_degil", "Bu hesap için bu geçiş yapılamaz.")
            if yeni == "kapali":
                bump_session(conn, user_id)
                close_nurse_access(conn, target)
            log_action(conn, admin["id"], "kullanici_durumu_degisti",
                       ayrinti={"hedef": user_id, "eski": target["durum"], "yeni": yeni})
            conn.commit()
        return jsonify(_admin_view(updated))

    return bp
