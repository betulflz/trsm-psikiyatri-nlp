"""Mobilden hasta oluşturma ve hastanın kendi adını metinden maskelemek için ad listesi.

Kimlik yalnız `hasta` tablosundadır: mobil hastada ad `ad_soyad` sütununda,
`dosya_adi` ise `mobil:<uuid>` biçiminde kimliksiz bir anahtardır. Arşiv (Excel)
hastalarında ad `dosya_adi` içindedir ve `ad_soyad` boştur.
"""
import unicodedata
import uuid
from datetime import date, datetime, timezone

from trsm.mobile_api.audit import log_action
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.highlights import _loose_fold as turkish_fold  # AYŞE/Ayşe, ILKAY/İlkay aynı sayılır
from trsm.mobile_api.queries import compute_age, parse_birth_date

KAYNAK = "mobil"
CINSIYETLER = ("Kadın", "Erkek")
MOBIL_ONEK = "mobil:"
MIN_AD_KELIME = 2
MAX_AD_UZUNLUK = 120


def _fold_name(value):
    return " ".join(turkish_fold(unicodedata.normalize("NFC", value or "")).split())


def _validate(body, today):
    if not isinstance(body, dict):
        body = {}
    name = body.get("ad_soyad")
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if len(name.split()) < MIN_AD_KELIME or len(name) > MAX_AD_UZUNLUK:
        raise RecordError("ad_gecersiz", "Ad ve soyad girin (en az iki kelime).")
    raw = body.get("dogum_tarihi")
    try:
        birth = date.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError:
        birth = None
    if birth is None or birth > today or birth.year < 1900:
        raise RecordError("dogum_tarihi_gecersiz", "Doğum tarihi YYYY-AA-GG biçiminde ve geçmişte olmalı.")
    gender = body.get("cinsiyet")
    if gender not in CINSIYETLER:
        raise RecordError("cinsiyet_gecersiz", "Cinsiyet Kadın ya da Erkek olmalı.")
    return unicodedata.normalize("NFC", name), birth, gender


def _find_duplicate(conn, name, birth):
    """Aynı ad + aynı doğum tarihli mobil hasta ya da arşivde aynı adlı dosya varsa id'sini döner."""
    wanted = _fold_name(name)
    for hasta_id, ad_soyad, dosya_adi, dogum in conn.execute(
        "SELECT id, ad_soyad, dosya_adi, dogum_tarihi FROM hasta ORDER BY id"
    ):
        if ad_soyad and _fold_name(ad_soyad) == wanted and parse_birth_date(dogum) == birth:
            return hasta_id
        if not ad_soyad and not dosya_adi.startswith(MOBIL_ONEK) and _fold_name(dosya_adi) == wanted:
            return hasta_id
    return None


def create_patient(conn, body, today, actor=None):
    """Hastayı yazar ve COMMIT eder ; API katmanı yalnız çağırır.

    Aynı ad + doğum tarihli (ya da arşivde aynı adlı) hasta varsa ve `yine_de_ekle`
    verilmemişse `hasta_var` hatası mevcut hastanın id'siyle fırlatılır.

    `actor` (oturumdaki kullanıcı sözlüğü) verilirse: doktor randevudan ya da kendisine atanır,
    hemşireye 8 saatlik erişim açılır (adlar gizlenir), işlem iz kaydına yazılır. Yinelenen kayıtta
    hemşireye erişim açılır; başka doktorun hastasını doktor göremez, id'si de verilmez.
    """
    name, birth, gender = _validate(body, today)
    if body.get("yine_de_ekle") is not True:
        existing = _find_duplicate(conn, name, birth)
        if existing is not None:
            raise _duplicate_error(conn, existing, actor, today)
    hasta_id = conn.execute(
        """INSERT INTO hasta (dosya_adi, ad_soyad, cinsiyet, dogum_tarihi, cinsiyet_kaynagi, dogum_tarihi_kaynagi)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (MOBIL_ONEK + uuid.uuid4().hex, name, gender, birth.strftime("%d.%m.%Y"), KAYNAK, KAYNAK),
    ).fetchone()[0]
    result = {"id": hasta_id, "ad": name, "cinsiyet": gender, "yas": compute_age(birth, today), "yinelenen": False}
    if actor is not None:
        # Yerel içe aktarma: assignment ve nurse_access bu modülden ad yardımcılarını alır (döngüyü önler).
        from trsm.mobile_api.assignment import apply_appointment, doctor_name
        from trsm.mobile_api.nurse_access import grant, mask_display_name

        result["doktor"] = doctor_name(conn, apply_appointment(conn, hasta_id, actor, today))
        if actor["rol"] == "hemsire":
            grant(conn, actor["id"], hasta_id, "hasta_acti", datetime.now(timezone.utc))
            result["ad"] = mask_display_name(name)
        log_action(conn, actor["id"], "hasta_acti", hasta_id)
    conn.commit()
    return result


def _duplicate_error(conn, existing, actor, today):
    message = "Aynı bilgilerle kayıtlı bir hasta var."
    if actor is None:
        return RecordError("hasta_var", message, hasta_id=existing)
    from trsm.mobile_api.assignment import apply_appointment, doctor_name
    from trsm.mobile_api.nurse_access import grant, mask_display_name

    doktor_id = apply_appointment(conn, existing, actor, today)  # randevu varsa ya da sahipsizse sahiplenir
    extra, hasta_id = {}, existing
    if actor["rol"] == "hemsire":
        grant(conn, actor["id"], existing, "yinelenen_hasta", datetime.now(timezone.utc))
        name = conn.execute("SELECT COALESCE(ad_soyad, dosya_adi) FROM hasta WHERE id = %s", (existing,)).fetchone()[0]
        extra = {"ad": mask_display_name(name), "doktor": doctor_name(conn, doktor_id)}
    elif doktor_id != actor["id"]:
        hasta_id = None  # başka doktorun hastası: varlığı sızdırılmaz
    conn.commit()
    return RecordError("hasta_var", message, hasta_id=hasta_id, extra=extra)


def patient_names(conn, hasta_id):
    """Maskelenecek adlar: `ad_soyad` ve (mobil olmayan) `dosya_adi`."""
    row = conn.execute("SELECT ad_soyad, dosya_adi FROM hasta WHERE id = %s", (hasta_id,)).fetchone()
    if row is None:
        return []
    return [value for value in row if value and not value.startswith(MOBIL_ONEK)]
