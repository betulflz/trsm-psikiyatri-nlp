"""Hemşirenin en az yetkili çalışma penceresi.

Hemşire doktor seçmez ve hasta listesinde gezinemez: yalnız kendi açtığı ya da adı ve doğum
tarihiyle TAM eşleştirdiği hastalara 8 saatlik erişimi olur. Erişim her istekte veritabanından
okunur (token'a yazılmaz) ve çıkışta ya da admin oturumu kapatınca hemen biter.
"""
import threading
import unicodedata
from collections import defaultdict, deque
from datetime import timedelta

from trsm.mobile_api.patients import MOBIL_ONEK, _fold_name
from trsm.mobile_api.queries import parse_birth_date

NURSE_WINDOW = timedelta(hours=8)


def _iso(moment):
    return moment.isoformat(timespec="seconds")


def grant(conn, hemsire_id, hasta_id, neden, now):
    """Açık erişim varsa süresini yeniler, yoksa yeni satır açar. Commit etmez."""
    until = _iso(now + NURSE_WINDOW)
    updated = conn.execute(
        "UPDATE hemsire_erisim SET bitis = %s WHERE hemsire_id = %s AND hasta_id = %s AND bitis > %s",
        (until, hemsire_id, hasta_id, _iso(now)),
    ).rowcount
    if not updated:
        conn.execute(
            "INSERT INTO hemsire_erisim (hemsire_id, hasta_id, baslangic, bitis, neden) VALUES (%s, %s, %s, %s, %s)",
            (hemsire_id, hasta_id, _iso(now), until, neden),
        )


def has_access(conn, hemsire_id, hasta_id, now):
    return conn.execute(
        "SELECT 1 FROM hemsire_erisim WHERE hemsire_id = %s AND hasta_id = %s AND bitis > %s",
        (hemsire_id, hasta_id, _iso(now)),
    ).fetchone() is not None


def close_all(conn, hemsire_id, now):
    conn.execute("UPDATE hemsire_erisim SET bitis = %s WHERE hemsire_id = %s AND bitis > %s", (_iso(now), hemsire_id, _iso(now)))


def accessible_patient_ids(conn, hemsire_id, now):
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT hasta_id FROM hemsire_erisim WHERE hemsire_id = %s AND bitis > %s ORDER BY hasta_id",
        (hemsire_id, _iso(now)),
    )]


def mask_display_name(name):
    """Her kelimenin ilk 2 harfi (kısa kelimede ilk harfi) + '***'."""
    words = unicodedata.normalize("NFC", name or "").split()
    return " ".join((word[:2] if len(word) > 2 else word[:1]) + "***" for word in words)


def find_exact(conn, ad_soyad, dogum_tarihi):
    """Katlanmış ad ve doğum tarihi birebir eşleşen TEK hasta; 0 ya da 2+ eşleşmede None."""
    wanted = _fold_name(ad_soyad)
    if not wanted:
        return None
    found = []
    for hasta_id, name, dosya_adi, dogum in conn.execute("SELECT id, ad_soyad, dosya_adi, dogum_tarihi FROM hasta ORDER BY id"):
        candidate = name or (dosya_adi if dosya_adi and not dosya_adi.startswith(MOBIL_ONEK) else None)
        if candidate and _fold_name(candidate) == wanted and parse_birth_date(dogum) == dogum_tarihi:
            found.append(hasta_id)
    return found[0] if len(found) == 1 else None


class SearchLimiter:
    """Kullanıcı başına kayan pencerede en fazla `max_calls` arama (bellek içi)."""

    def __init__(self, max_calls=20, window_seconds=600):
        self.max_calls, self.window = max_calls, window_seconds
        self._calls = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, user_id, now):
        with self._lock:
            calls = self._calls[user_id]
            while calls and calls[0] <= now - self.window:
                calls.popleft()
            if len(calls) >= self.max_calls:
                return False
            calls.append(now)
            return True
