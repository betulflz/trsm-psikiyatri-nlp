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

COLUMNS = ["kaynak_klasor", "dosya_adi", "sayfa_no", "atanan_tur", "dogru_mu"]


def export_page_type_check(database_url, out_path, n=30, seed=42):
    with get_connection(database_url) as conn:
        pages = conn.execute(
            """SELECT hd.kaynak_klasor, hd.dosya_adi, bs.sayfa_no, b.form_kodu
               FROM belge_sayfa bs
               JOIN belge b ON b.id = bs.belge_id
               JOIN hasta_dosya hd ON hd.dosya_adi = b.kaynak_dosya_adi
               WHERE bs.tur_kaynagi = 'onceki_sayfa'
               ORDER BY bs.id"""
        ).fetchall()
    chosen = random.Random(seed).sample(pages, min(n, len(pages)))
    chosen.sort(key=lambda row: (row[1], row[2]))
    out_path = Path(out_path).expanduser()
    with open(out_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for folder, filename, page, form_code in chosen:
            writer.writerow([_sanitize_csv_field(v) for v in (folder, filename, page, form_code)] + [""])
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
