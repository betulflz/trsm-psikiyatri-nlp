"""Hasta → doktor ataması: randevu listesinden eşleştirme, atama geçmişi, görünürlük.

Hiçbir fonksiyon commit etmez; çağıran (uç nokta) işlemi commit eder. Doktoru insan seçmez:
sistem randevudan bulur; emin değilse tahmin etmez (hasta "atanmamış" kalır).
"""
from datetime import date, datetime, timedelta, timezone

from trsm.mobile_api.appointment_file import fold_doctor_name
from trsm.mobile_api.audit import log_action, now_iso
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.patients import MOBIL_ONEK, _fold_name
from trsm.mobile_api.queries import parse_birth_date

APPOINTMENT_KEEP_DAYS = 2
UNASSIGNED_RECENT_HOURS = 48
_REASSIGN_SHAPES = ("degistirildi", "admin_atadi")


def current_doctor(conn, hasta_id):
    row = conn.execute("SELECT doktor_id FROM hasta_doktor WHERE hasta_id = %s AND bitis IS NULL", (hasta_id,)).fetchone()
    return row[0] if row else None


def doctor_name(conn, doktor_id):
    row = conn.execute("SELECT ad_soyad FROM kullanici WHERE id = %s", (doktor_id,)).fetchone() if doktor_id else None
    return row[0] if row else None


def own_patient_ids(conn, doktor_id):
    return {r[0] for r in conn.execute("SELECT hasta_id FROM hasta_doktor WHERE doktor_id = %s AND bitis IS NULL", (doktor_id,))}


def can_view_patient(conn, user, hasta_id):
    return user["rol"] == "doktor" and current_doctor(conn, hasta_id) == user["id"]


def patient_match_name(conn, hasta_id):
    """(katlanmış ad, doğum tarihi) — mobil hastada ad_soyad, arşiv hastasında dosya_adi."""
    row = conn.execute("SELECT ad_soyad, dosya_adi, dogum_tarihi FROM hasta WHERE id = %s", (hasta_id,)).fetchone()
    if row is None:
        return None
    ad_soyad, dosya_adi, dogum = row
    name = ad_soyad or (dosya_adi if dosya_adi and not dosya_adi.startswith(MOBIL_ONEK) else None)
    return (_fold_name(name), parse_birth_date(dogum)) if name else None


def _same_name_patients(conn, name):
    count = 0
    for ad_soyad, dosya_adi in conn.execute("SELECT ad_soyad, dosya_adi FROM hasta"):
        candidate = ad_soyad or (dosya_adi if dosya_adi and not dosya_adi.startswith(MOBIL_ONEK) else None)
        if candidate and _fold_name(candidate) == name:
            count += 1
    return count


def find_appointment(conn, hasta_id, today):
    """(randevu_id, doktor_id) ya da None; çakışma varsa otomatik atama yapılmaz."""
    info = patient_match_name(conn, hasta_id)
    if info is None:
        return None
    name, birth = info
    same_name = _same_name_patients(conn, name)
    for day in (today, today - timedelta(days=1)):
        matches = []
        blocked = False
        rows = conn.execute(
            """SELECT id, doktor_id, dogum_tarihi, hasta_id FROM randevu
               WHERE tarih = %s AND ad_soyad_katli = %s ORDER BY id DESC""",
            (day.isoformat(), name),
        )
        for randevu_id, doktor_id, dogum, bound_patient in rows:
            if bound_patient is not None and bound_patient != hasta_id:
                blocked = True
                continue
            if dogum is not None:
                if birth is None or date.fromisoformat(dogum) != birth:
                    continue
                # Dated appointment: uniqueness is over the full (name, DOB) identity.
                identity_matches = 0
                for patient_id, ad, dosya, patient_birth in conn.execute(
                    "SELECT id, ad_soyad, dosya_adi, dogum_tarihi FROM hasta"
                ):
                    candidate = ad or (dosya if dosya and not dosya.startswith(MOBIL_ONEK) else None)
                    if candidate and _fold_name(candidate) == name and parse_birth_date(patient_birth) == birth:
                        identity_matches += 1
                if identity_matches != 1:
                    blocked = True
                    continue
            elif same_name != 1:
                blocked = True
                continue
            matches.append((randevu_id, doktor_id))
        # Evaluate every same-day row before falling back to yesterday.
        if blocked:
            return None
        if matches:
            return matches[0] if len({d for _, d in matches}) == 1 else None
    return None


def assign(conn, hasta_id, doktor_id, sekil, actor_id, randevu_id=None):
    role = conn.execute("SELECT rol, durum FROM kullanici WHERE id = %s", (doktor_id,)).fetchone()
    if role is None or role[0] != "doktor" or role[1] != "aktif":
        raise RecordError("doktor_gecersiz", "Seçilen kullanıcı bir doktor değil.")
    previous = current_doctor(conn, hasta_id)
    if previous == doktor_id:
        return
    now = now_iso()
    if previous is not None:
        conn.execute("UPDATE hasta_doktor SET bitis = %s WHERE hasta_id = %s AND bitis IS NULL", (now, hasta_id))
    conn.execute(
        """INSERT INTO hasta_doktor (hasta_id, doktor_id, baslangic, atama_sekli, randevu_id, atayan_kullanici_id)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (hasta_id, doktor_id, now, sekil, randevu_id, actor_id),
    )
    log_action(conn, actor_id, "doktor_degistirdi" if sekil in _REASSIGN_SHAPES else "doktor_atandi",
               hasta_id, {"sekil": sekil, "eski": previous, "yeni": doktor_id})


def apply_appointment(conn, hasta_id, actor, today):
    """Randevudan doktoru bulup atar; randevu yoksa ve hastayı doktor açtıysa doktorun kendisine atar."""
    found = find_appointment(conn, hasta_id, today)
    previous = current_doctor(conn, hasta_id)
    if found is not None:
        randevu_id, doktor_id = found
        conn.execute("UPDATE randevu SET hasta_id = %s WHERE id = %s", (hasta_id, randevu_id))
        if doktor_id != previous:
            assign(conn, hasta_id, doktor_id, "randevu", actor["id"], randevu_id)
    elif previous is None and actor["rol"] == "doktor":
        assign(conn, hasta_id, actor["id"], "doktor_acti", actor["id"])
    return current_doctor(conn, hasta_id)


def unassigned_patient_ids(conn, now):
    """Doktoru olmayan ve ilgilenilen hastalar: bekleyen raporu olan ya da son 48 saatte hemşire erişimi açılan.
    Dokunulmamış arşiv hastaları bu listeye girmez."""
    since = (now - timedelta(hours=UNASSIGNED_RECENT_HOURS)).isoformat(timespec="seconds")
    return [r[0] for r in conn.execute(
        """SELECT h.id FROM hasta h
           WHERE NOT EXISTS (SELECT 1 FROM hasta_doktor d WHERE d.hasta_id = h.id AND d.bitis IS NULL)
             AND (EXISTS (SELECT 1 FROM bekleyen_rapor b WHERE b.hasta_id = h.id AND b.durum = 'bekliyor')
                  OR EXISTS (SELECT 1 FROM hemsire_erisim e WHERE e.hasta_id = h.id AND e.baslangic >= %s))
           ORDER BY h.id""",
        (since,),
    )]


def retry_unassigned(conn, actor_id, today):
    assigned = 0
    for hasta_id in unassigned_patient_ids(conn, datetime.now(timezone.utc)):
        found = find_appointment(conn, hasta_id, today)
        if found is None:
            continue
        conn.execute("UPDATE randevu SET hasta_id = %s WHERE id = %s", (hasta_id, found[0]))
        assign(conn, hasta_id, found[1], "randevu", actor_id, found[0])
        assigned += 1
    return assigned


def store_appointments(conn, parsed, uploader_id, today):
    conn.execute("DELETE FROM randevu WHERE tarih < %s", ((today - timedelta(days=APPOINTMENT_KEEP_DAYS)).isoformat(),))
    doctors = {
        fold_doctor_name(adi): doktor_id
        for doktor_id, adi in conn.execute("SELECT id, randevu_adi FROM kullanici WHERE rol = 'doktor' AND durum = 'aktif' AND randevu_adi IS NOT NULL")
    }
    prepared, unknown = [], 0
    for row in parsed.rows:
        doktor_id = doctors.get(row.doktor_katli)
        if doktor_id is None:
            unknown += 1
            continue
        prepared.append((row, doktor_id, (row.tarih or today).isoformat()))
    # Silme kapsamı yüklenen dosyanın kendi günleridir (doktoru tanınmayan satırlar dahil):
    # eski, eşleşmemiş satırlar yeni listede yoksa bayat kalıp yanlış atama üretmesin.
    for day in {(row.tarih or today).isoformat() for row in parsed.rows}:
        conn.execute("DELETE FROM randevu WHERE tarih = %s AND hasta_id IS NULL", (day,))
    now = now_iso()
    for row, doktor_id, day in prepared:
        conn.execute(
            """INSERT INTO randevu (tarih, ad_soyad_katli, dogum_tarihi, doktor_id, yukleme_zamani, yukleyen_kullanici_id)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (day, row.ad_soyad_katli, row.dogum_tarihi.isoformat() if row.dogum_tarihi else None, doktor_id, now, uploader_id),
        )
    matched = retry_unassigned(conn, uploader_id, today)
    manual_review = 0
    seen_review_keys = set()
    for row in parsed.rows:
        key = (row.ad_soyad_katli, row.dogum_tarihi if row.dogum_tarihi else None)
        if key in seen_review_keys:
            continue
        seen_review_keys.add(key)
        if row.dogum_tarihi is None:
            duplicates = _same_name_patients(conn, row.ad_soyad_katli)
        else:
            duplicates = 0
            for _, ad, dosya, birth in conn.execute("SELECT id, ad_soyad, dosya_adi, dogum_tarihi FROM hasta"):
                candidate = ad or (dosya if dosya and not dosya.startswith(MOBIL_ONEK) else None)
                if candidate and _fold_name(candidate) == row.ad_soyad_katli and parse_birth_date(birth) == row.dogum_tarihi:
                    duplicates += 1
        if duplicates > 1:
            manual_review += 1
    summary = {
        "eklenen": len(prepared), "taninmayan_doktor": unknown, "bos_satir": parsed.bos_satir,
        "hatali_tarih": parsed.hatali_tarih, "iptal": parsed.iptal, "eslesen_hasta": matched,
        "elle_inceleme_gerekli": manual_review,
        "bulunan_sutunlar": parsed.bulunan_sutunlar,
    }
    log_action(conn, uploader_id, "randevu_yukledi", ayrinti={k: v for k, v in summary.items() if k != "bulunan_sutunlar"})
    return summary


def visible_person_filter(conn, user_id, env):
    """Kişi düzeyindeki demo analizlerinde görünür hasta kimlikleri; None = süzme yok.

    Oturum yoksa (yalnız yerel geliştirme) ya da TRSM_KISI_ANALIZI_TUMU=1 ise süzülmez;
    aksi halde doktor yalnız kendi hastalarını görür."""
    if user_id is None or env.get("TRSM_KISI_ANALIZI_TUMU") == "1":
        return None
    return own_patient_ids(conn, user_id)


def filter_candidates(rows, allowed_ids):
    return list(rows) if allowed_ids is None else [row for row in rows if row["hasta_id"] in allowed_ids]
