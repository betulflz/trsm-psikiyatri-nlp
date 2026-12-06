"""Google giriş akışının durumu: state/PKCE kaydı, tamamlama ve tek kullanımlık kod.

Her ``state`` 10 dakika geçerli ve tek kullanımlıktır; uygulamaya dönen ``kod`` 60 saniye geçerli ve tek
kullanımlıktır (veritabanında yalnız SHA-256 özeti tutulur). Hesap durumu kararları burada verilir.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from trsm.mobile_api.audit import log_action
from trsm.mobile_api.google_oauth import make_pkce
from trsm.mobile_api.users import create_google_user, find_by_google_sub, get_user, link_google

AMACLAR = ("giris", "kayit", "bagla")
ROL_TALEPLERI = ("doktor", "hemsire")
STATE_SURESI = timedelta(minutes=10)
KOD_SURESI = timedelta(seconds=60)
MAX_URL = 300
EXPO_YOLU = "/--/google"


def valid_return_url(url, expo_hosts=()):
    """Uygulamaya dönüş adresi: ``psikord://google``; Expo Go (``exp``/``exps``) adresi yalnız işletmecinin
    ``expo_hosts`` listesine birebir yazdığı sunucular için kabul edilir (varsayılan: hiçbiri).

    Expo adresi kodu başka bir sunucuya götürebileceğinden (ör. herkesin alabildiği ``*.exp.direct`` tüneli)
    ne özel IP aralığı ne de bir alan sonekiyle genel kabul yapılır.
    """
    if not isinstance(url, str) or not url or len(url) > MAX_URL or any(c.isspace() for c in url):
        return False
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        return False
    if parts.query or parts.fragment or "@" in parts.netloc or "\\" in url:
        return False
    if parts.scheme == "psikord":
        return parts.netloc == "google" and parts.path == ""
    if parts.scheme in ("exp", "exps"):
        allowed = {h.strip().lower() for h in expo_hosts if h and h.strip()}
        return parts.path == EXPO_YOLU and bool(host) and host.lower() in allowed
    return False


def _now(now):
    return now or datetime.now(timezone.utc)


def _iso(moment):
    return moment.isoformat(timespec="seconds")


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def start(conn, amac, geri_donus, *, ad_soyad=None, rol_talebi=None, kullanici_id=None, expo_hosts=(), now=None):
    """Yeni akış kaydı açar. Dönüş: {"state", "verifier", "challenge", "istemci_gizli"}.

    ``istemci_gizli`` yalnız akışı başlatan uygulamaya verilir; kod ancak onunla bozdurulabilir.
    """
    if amac not in AMACLAR:
        raise ValueError("Geçersiz amaç.")
    if not valid_return_url(geri_donus, expo_hosts):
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
    client_secret = secrets.token_urlsafe(32)
    conn.execute(
        """INSERT INTO google_oturum (state, amac, verifier, geri_donus, ad_soyad, rol_talebi, kullanici_id,
                                      istemci_ozeti, bitis)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (state, amac, verifier, geri_donus, ad_soyad, rol_talebi if amac == "kayit" else None,
         kullanici_id, _digest(client_secret), _iso(moment + STATE_SURESI)),
    )
    conn.commit()
    return {"state": state, "verifier": verifier, "challenge": challenge, "istemci_gizli": client_secret}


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
        # Bağlama burada yapılmaz: yabancının başlattığı akışı kurban tamamlasa da hesap bağlanmasın diye
        # kod bozdurulurken oturum ve istemci gizlisi doğrulandıktan sonra bağlanır (bkz. redeem).
        owner = find_by_google_sub(conn, sub)
        if owner is not None and owner["id"] != record["kullanici_id"]:
            return "baska_hesapta", None
        conn.execute("UPDATE google_oturum SET bagla_sub = %s, bagla_eposta = %s WHERE state = %s", (sub, email, state))
        return "baglanacak", _issue_code(conn, state, record["kullanici_id"], moment)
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
    if user["durum"] == "kapali":
        return "kapali", None
    if record["amac"] == "kayit":
        return "zaten_kayitli", None  # kayıt ekranından giriş yapılmaz; uygulama "giriş yapın" der
    return "tamam", _issue_code(conn, state, user["id"], moment)


def fail(conn, state, sonuc, *, now=None):
    """Google/değişim hatasında state'i tüketir; {"geri_donus","sonuc"} ya da (geçersizse) None."""
    record = _consume(conn, state, _now(now))
    conn.commit()
    return {"geri_donus": record["geri_donus"], "sonuc": sonuc} if record else None


def redeem(conn, kod, istemci_gizli, *, session_user_id=None, now=None):
    """Kodu bir kez bozdurur. Dönüş: {"kullanici": ..., "amac": "giris" | "bagla"} ya da None.

    Kod, onu başlatan uygulamanın ``istemci_gizli``'siyle gelmelidir; gizli yanlışsa kod yine de yakılır.
    ``bagla`` amacında ayrıca kodu başlatan kullanıcının oturumu (``session_user_id``) gerekir ve Google
    kimliği ancak burada hesaba bağlanır. Hesap aktif değilse None.
    """
    row = conn.execute(
        """UPDATE google_oturum SET kod_ozeti = NULL
           WHERE kod_ozeti = %s AND kod_bitis > %s
           RETURNING kod_kullanici_id, istemci_ozeti, amac, bagla_sub, bagla_eposta""",
        (_digest(kod or ""), _iso(_now(now))),
    ).fetchone()
    if row is None or not secrets.compare_digest(row[1], _digest(istemci_gizli or "")):
        conn.commit()
        return None
    user_id, _, amac, link_sub, link_email = row
    if amac == "bagla" and (session_user_id != user_id or not link_google(conn, user_id, link_sub, link_email)):
        conn.commit()
        return None
    if amac == "bagla":
        log_action(conn, user_id, "google_baglandi")
    conn.commit()
    user = get_user(conn, user_id)
    return {"kullanici": user, "amac": amac} if user is not None and user["durum"] == "aktif" else None
