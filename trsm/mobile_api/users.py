"""Mobil uygulama kullanıcıları: oluşturma, şifre doğrulama, okuma."""
import secrets
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

ROLLER = ("admin", "doktor", "hemsire")
_KEYS = ("id", "kullanici_adi", "ad_soyad", "rol", "sifre_hash", "google_sub", "google_eposta", "oturum_surumu", "randevu_adi", "durum", "rol_talebi", "olusturma_zamani")
_SELECT = "SELECT " + ", ".join(_KEYS) + " FROM kullanici"


def _to_user(row):
    return dict(zip(_KEYS, row)) if row is not None else None


def ensure_user(conn, kullanici_adi, ad_soyad, rol, sifre):
    """Kullanıcı yoksa oluşturur; varsa hiçbir alanına (şifre dahil) dokunmaz."""
    if rol not in ROLLER:
        raise ValueError(f"Bilinmeyen rol: {rol}")
    if conn.execute("SELECT 1 FROM kullanici WHERE kullanici_adi = %s", (kullanici_adi,)).fetchone():
        return False
    conn.execute(
        """INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, olusturma_zamani)
           VALUES (%s, %s, %s, %s, %s)""",
        (
            kullanici_adi,
            ad_soyad,
            rol,
            generate_password_hash(sifre),
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    )
    conn.commit()
    return True


def authenticate(conn, kullanici_adi, sifre):
    user = _to_user(conn.execute(_SELECT + " WHERE kullanici_adi = %s", (kullanici_adi,)).fetchone())
    if user is None or user["durum"] != "aktif" or not check_password_hash(user["sifre_hash"], sifre):
        return None
    return user


def get_user(conn, user_id):
    return _to_user(conn.execute(_SELECT + " WHERE id = %s", (user_id,)).fetchone())


def list_users(conn):
    return [_to_user(row) for row in conn.execute(_SELECT + " ORDER BY id")]


def bump_session(conn, user_id):
    """Kullanıcının bütün eski token'larını geçersiz kılar; commit etmez."""
    conn.execute("UPDATE kullanici SET oturum_surumu = oturum_surumu + 1 WHERE id = %s", (user_id,))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_by_google_sub(conn, sub):
    return _to_user(conn.execute(_SELECT + " WHERE google_sub = %s", (sub,)).fetchone())


def _free_username(conn, email):
    base = (email.split("@")[0].strip().lower() or "kullanici")[:50]
    name, n = base, 1
    while conn.execute("SELECT 1 FROM kullanici WHERE kullanici_adi = %s", (name,)).fetchone():
        n += 1
        name = f"{base}-{n}"
    return name


def create_google_user(conn, email, sub, ad_soyad, rol_talebi):
    """Yönetici onayı bekleyen hesap açar. Şifresi kullanılamaz (rastgele özet): yalnız Google ile girilir."""
    if rol_talebi not in ("doktor", "hemsire"):
        raise ValueError(f"Geçersiz rol talebi: {rol_talebi}")
    user_id = conn.execute(
        """INSERT INTO kullanici (kullanici_adi, ad_soyad, rol, sifre_hash, google_sub, google_eposta,
                                  durum, rol_talebi, olusturma_zamani)
           VALUES (%s, %s, %s, %s, %s, %s, 'bekliyor', %s, %s) RETURNING id""",
        (_free_username(conn, email), ad_soyad, rol_talebi, generate_password_hash(secrets.token_urlsafe(32)),
         sub, email, rol_talebi, _now()),
    ).fetchone()[0]
    conn.commit()
    return get_user(conn, user_id)


def link_google(conn, user_id, sub, email):
    owner = find_by_google_sub(conn, sub)
    if owner is not None and owner["id"] != user_id:
        return False
    conn.execute("UPDATE kullanici SET google_sub = %s, google_eposta = %s WHERE id = %s", (sub, email, user_id))
    conn.commit()
    return True


def list_pending(conn):
    return [_to_user(row) for row in conn.execute(_SELECT + " WHERE durum = 'bekliyor' ORDER BY id")]


def decide(conn, user_id, admin_id, approve, rol=None):
    """Bekleyen hesabı onaylar ya da reddeder; bekleyen değilse None. Commit ETMEZ: çağıran, iz kaydıyla
    birlikte tek işlemde commit eder. Geçiş koşullu UPDATE ile atomiktir (eşzamanlı ikinci karar None alır)."""
    user = get_user(conn, user_id)
    if user is None or user["durum"] != "bekliyor":
        return None
    if approve:
        rol = rol or user["rol_talebi"]
        if rol not in ROLLER:
            raise ValueError(f"Bilinmeyen rol: {rol}")
        row = conn.execute(
            """UPDATE kullanici SET durum = 'aktif', rol = %s, onaylayan_id = %s, onay_zamani = %s
               WHERE id = %s AND durum = 'bekliyor' RETURNING id""",
            (rol, admin_id, _now(), user_id),
        ).fetchone()
    else:
        row = conn.execute(
            """UPDATE kullanici SET durum = 'reddedildi', onaylayan_id = %s, onay_zamani = %s
               WHERE id = %s AND durum = 'bekliyor' RETURNING id""",
            (admin_id, _now(), user_id),
        ).fetchone()
    return get_user(conn, user_id) if row is not None else None


MIN_SIFRE = 8
MAX_SIFRE = 128
# Yöneticinin elle yapabildiği geçişler (onay/ret ayrıdır: decide).
DURUM_GECISLERI = {("reddedildi", "bekliyor"), ("aktif", "kapali"), ("kapali", "aktif")}


def sifre_gecerli(sifre):
    return isinstance(sifre, str) and MIN_SIFRE <= len(sifre) <= MAX_SIFRE


def set_password(conn, user_id, yeni_sifre):
    """Şifreyi değiştirir ve bütün eski token'ları geçersiz kılar; commit etmez."""
    conn.execute(
        "UPDATE kullanici SET sifre_hash = %s, oturum_surumu = oturum_surumu + 1 WHERE id = %s",
        (generate_password_hash(yeni_sifre), user_id),
    )


def set_role(conn, user_id, rol):
    """Aktif ya da kapalı hesabın rolünü değiştirir; commit etmez."""
    if rol not in ROLLER:
        raise ValueError(f"Bilinmeyen rol: {rol}")
    conn.execute("UPDATE kullanici SET rol = %s WHERE id = %s", (rol, user_id))


def set_status(conn, user_id, yeni):
    """Yönetici geçişi (DURUM_GECISLERI). Geçersizse None; commit etmez."""
    user = get_user(conn, user_id)
    if user is None or (user["durum"], yeni) not in DURUM_GECISLERI:
        return None
    conn.execute("UPDATE kullanici SET durum = %s WHERE id = %s AND durum = %s", (yeni, user_id, user["durum"]))
    return get_user(conn, user_id)
