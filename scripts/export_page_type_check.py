"""'önceki sayfa' kuralıyla türü atanan sayfalardan rastgele bir kontrol listesi üretir.

Dosya proje sahibinin masaüstüne yazılır; kişi klasörü ve PDF adı içerir, bu yüzden
ekrana yalnızca satır sayısı yazılır. Proje sahibi `dogru_mu` sütununu doldurur.
"""
import argparse
import csv
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from trsm.db import get_connection
from trsm.validation_export import _sanitize_csv_field

COLUMNS = ["kaynak_klasor", "dosya_adi", "sayfa_no", "atanan_tur", "tur_kaynagi", "dogru_mu"]
HEURISTIC_SOURCES = ("onceki_sayfa", "govde_kelime")


def export_page_type_check(database_url, out_path, n=30, seed=42):
    with get_connection(database_url) as conn:
        pages = conn.execute(
            """SELECT hd.kaynak_klasor, hd.dosya_adi, bs.sayfa_no, b.form_kodu, bs.tur_kaynagi
               FROM belge_sayfa bs
               JOIN belge b ON b.id = bs.belge_id
               JOIN hasta_dosya hd ON hd.dosya_adi = b.kaynak_dosya_adi
               WHERE bs.tur_kaynagi IN ('onceki_sayfa', 'govde_kelime')
               ORDER BY bs.id"""
        ).fetchall()
    rng = random.Random(seed)
    chosen = []
    for source in HEURISTIC_SOURCES:  # her tahmin yöntemi kendi hata oranıyla ölçülür
        group = [row for row in pages if row[4] == source]
        chosen += rng.sample(group, min(n, len(group)))
    chosen.sort(key=lambda row: (row[1], row[2]))
    out_path = Path(out_path).expanduser()
    with open(out_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for folder, filename, page, form_code, source in chosen:
            writer.writerow([_sanitize_csv_field(v) for v in (folder, filename, page, form_code, source)] + [""])
    return len(chosen)


def main():
    parser = argparse.ArgumentParser(description="Sayfa türü kontrol listesi üretir")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--out", default="~/Desktop/sayfa_turu_kontrol.csv")
    parser.add_argument("--n", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    written = export_page_type_check(args.database_url, args.out, args.n, args.seed)
    print(f"yazıldı: {written} satır")


if __name__ == "__main__":
    main()
