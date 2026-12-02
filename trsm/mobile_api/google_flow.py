"""Google giriş akışının durumu: state/PKCE kaydı, tamamlama ve tek kullanımlık kod.

Her ``state`` 10 dakika geçerli ve tek kullanımlıktır; uygulamaya dönen ``kod`` 60 saniye geçerli ve tek
kullanımlıktır (veritabanında yalnız SHA-256 özeti tutulur). Hesap durumu kararları burada verilir.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from trsm.mobile_api.audit import log_action
from trsm.mobile_api.google_oauth import make_pkce
from trsm.mobile_api.users import create_google_user, find_by_google_sub, get_user, link_google

RETURN_SCHEMES = ("psikord", "exp", "exps")
AMACLAR = ("giris", "kayit", "bagla")
ROL_TALEPLERI = ("doktor", "hemsire")
STATE_SURESI = timedelta(minutes=10)
KOD_SURESI = timedelta(seconds=60)
MAX_URL = 300
_URL = re.compile(r"^([a-z][a-z0-9+.-]*)://\S+$")


def valid_return_url(url):
    if not isinstance(url, str) or not url or len(url) > MAX_URL:
        return False
    match = _URL.match(url)
    return bool(match) and match.group(1) in RETURN_SCHEMES


def _now(now):
    return now or datetime.now(timezone.utc)


def _iso(moment):
    return moment.isoformat(timespec="seconds")


def _digest(kod):
    return hashlib.sha256(kod.encode()).hexdigest()


def start(conn, amac, geri_donus, *, ad_soyad=None, rol_talebi=None, kullanici_id=None, now=None):
    """Yeni akış kaydı açar. Dönüş: {"state", "verifier", "challenge"}."""
    if amac not in AMACLAR:
        raise ValueError("Geçersiz amaç.")
    if not valid_return_url(geri_donus):
        raise ValueError("Geçersiz geri dönüş adresi.")
    if amac == "kayit":
        ad_soyad = (ad_soyad or "").strip()
        if not 2 <= len(ad_soyad) <= 80:
            raise ValueError("Ad soyad 2–80 karakter olmalı.")
        if rol_talebi not in ROL_TALEPLERI:
            raise ValueError("Geçersiz rol talebi.")
    if amac == "bagla" and not kullanici_id:
        raise ValueError("Bağlama için oturum gerekir.")
    moment = _now(now)
    conn.execute(  # süresi dolmuş kayıtlar burada temizlenir
        "DELETE FROM google_oturum WHERE bitis < %s AND (kod_bitis IS NULL OR kod_bitis < %s)",
        (_iso(moment), _iso(moment)),
    )
    state = secrets.token_urlsafe(32)
    verifier, challenge = make_pkce()
    conn.execute(
        """INSERT INTO google_oturum (state, amac, verifier, geri_donus, ad_soyad, rol_talebi, kullanici_id, bitis)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (state, amac, verifier, geri_donus, ad_soyad, rol_talebi if amac == "kayit" else None,
         kullanici_id, _iso(moment + STATE_SURESI)),
    )
    conn.commit()
    return {"state": state, "verifier": verifier, "challenge": challenge}


def lookup(conn, state, *, now=None):
    """Geçerli (kullanılmamış, süresi dolmamış) state için {"amac","verifier","geri_donus"}; yoksa None."""
    row = conn.execute(
        "SELECT amac, verifier, geri_donus FROM google_oturum WHERE state = %s AND NOT kullanildi AND bitis > %s",
        (state, _iso(_now(now))),
    ).fetchone()
    return {"amac": row[0], "verifier": row[1], "geri_donus": row[2]} if row else None


def _consume(conn, state, moment):
    """State'i atomik olarak tüketir ve kaydı döner; geçersizse None."""
    row = conn.execute(
        """UPDATE google_oturum SET kullanildi = TRUE
           WHERE state = %s AND NOT kullanildi AND bitis > %s
           RETURNING amac, geri_donus, ad_soyad, rol_talebi, kullanici_id""",
        (state, _iso(moment)),
    ).fetchone()
    return dict(zip(("amac", "geri_donus", "ad_soyad", "rol_talebi", "kullanici_id"), row)) if row else None


def _issue_code(conn, state, user_id, moment):
    kod = secrets.token_urlsafe(32)
    conn.execute(
        "UPDATE google_oturum SET kod_ozeti = %s, kod_kullanici_id = %s, kod_bitis = %s WHERE state = %s",
        (_digest(kod), user_id, _iso(moment + KOD_SURESI), state),
    )
    return kod


def complete(conn, state, identity, *, now=None):
    """Google kimliği doğrulandıktan sonra akışı sonuçlandırır. Dönüş: {"geri_donus","sonuc","kod"}."""
    moment = _now(now)
    record = _consume(conn, state, moment)
    if record is None:
        conn.rollback()
        raise ValueError("Geçersiz ya da süresi dolmuş state.")
    sonuc, kod = _decide(conn, record, identity, state, moment)
    conn.commit()
    return {"geri_donus": record["geri_donus"], "sonuc": sonuc, "kod": kod}


def _decide(conn, record, identity, state, moment):
    sub, email = identity["sub"], identity["email"]
    if record["amac"] == "bagla":
        if not link_google(conn, record["kullanici_id"], sub, email):
            return "baska_hesapta", None
        log_action(conn, record["kullanici_id"], "google_baglandi")
        return "baglandi", None
    user = find_by_google_sub(conn, sub)
    if user is None:
        if record["amac"] == "giris":
            return "kayitli_degil", None
        user = create_google_user(conn, email, sub, record["ad_soyad"], record["rol_talebi"])
        log_action(conn, user["id"], "google_kayit")
        return "kayit_alindi", None
    if user["durum"] == "bekliyor":
        return "bekliyor", None
    if user["durum"] == "reddedildi":
        return "reddedildi", None
    return "tamam", _issue_code(conn, state, user["id"], moment)


def fail(conn, state, sonuc, *, now=None):
    """Google/değişim hatasında state'i tüketir; {"geri_donus","sonuc"} ya da (geçersizse) None."""
    record = _consume(conn, state, _now(now))
    conn.commit()
    return {"geri_donus": record["geri_donus"], "sonuc": sonuc} if record else None


def redeem(conn, kod, *, now=None):
    """Kodu bir kez bozdurur; hesap hâlâ aktifse kullanıcıyı döner."""
    row = conn.execute(
        """UPDATE google_oturum SET kod_ozeti = NULL
           WHERE kod_ozeti = %s AND kod_bitis > %s RETURNING kod_kullanici_id""",
        (_digest(kod or ""), _iso(_now(now))),
    ).fetchone()
    conn.commit()
    if row is None:
        return None
    user = get_user(conn, row[0])
    return user if user is not None and user["durum"] == "aktif" else None
