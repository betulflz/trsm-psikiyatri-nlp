"""İz kaydı: kim, ne zaman, hangi işlemi yaptı. Hasta adı ve rapor metni buraya yazılmaz."""
import json
from datetime import datetime, timezone

ISLEMLER = frozenset({
    "randevu_yukledi", "hasta_acti", "hasta_bul", "rapor_gonderdi", "rapor_onayladi",
    "rapor_reddetti", "doktor_atandi", "doktor_degistirdi", "cikis", "oturum_kapatildi",
    "google_kayit", "google_baglandi", "kullanici_onayladi", "kullanici_reddetti",
    "sifre_degistirdi", "sifre_sifirlandi", "rol_degistirdi", "kullanici_durumu_degisti",
})


def now_iso(now=None):
    return (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def log_action(conn, kullanici_id, islem, hasta_id=None, ayrinti=None):
    """Kaydı yazar; commit etmez (çağıran işlemle birlikte commit edilir)."""
    if islem not in ISLEMLER:
        raise ValueError(f"Bilinmeyen işlem: {islem}")
    conn.execute(
        "INSERT INTO islem_kaydi (kullanici_id, islem, hasta_id, ayrinti, zaman) VALUES (%s, %s, %s, %s, %s)",
        (kullanici_id, islem, hasta_id, json.dumps(ayrinti) if ayrinti is not None else None, now_iso()),
    )
