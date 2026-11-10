import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from trsm.pipeline import DatabaseNotEmptyError
from trsm.typed_pipeline import run_typed_pipeline


def main():
    parser = argparse.ArgumentParser(
        description="Mevcut OCR Excel'inden tür bazlı veritabanını sıfırdan kurar"
    )
    parser.add_argument("--excel", required=True, help="OCR Excel dosyası")
    parser.add_argument("--header-csv", required=True, help="Sayfa başlık CSV'si (kod,yol,sayfa)")
    parser.add_argument("--source-root", action="append", required=True,
                        help="PDF kök klasörü (birden çok kez verilebilir)")
    parser.add_argument("--database-url", required=True, help="Hedef (yeni) PostgreSQL adresi")
    parser.add_argument("--manual-demographics", default=None,
                        help="dosya_adi, dogum_tarihi, cinsiyet başlıklı elle doğrulanmış Excel")
    parser.add_argument("--legacy-database-url", default=None,
                        help="Kullanıcıların ve ANON kayıtlarının alınacağı eski veritabanı (salt okunur)")
    parser.add_argument("--overwrite", action="store_true",
                        help="Hedef veritabanı doluysa yalnızca onu silip yeniden kur")
    args = parser.parse_args()

    expand = lambda value: str(Path(value).expanduser())
    try:
        report = run_typed_pipeline(
            expand(args.excel),
            expand(args.header_csv),
            [expand(root) for root in args.source_root],
            args.database_url,
            manual_demographics_path=expand(args.manual_demographics) if args.manual_demographics else None,
            legacy_database_url=args.legacy_database_url,
            overwrite=args.overwrite,
        )
    except (DatabaseNotEmptyError, ValueError) as error:
        # Mesajlar hasta/PDF adı taşımayacak biçimde yazılmıştır; traceback basılmaz.
        print(f"Durduruldu: {error}")
        return 1
    # Yalnızca toplu sayılar yazılır; hasta adı, dosya adı, metin yazılmaz.
    for key, value in report.items():
        if isinstance(value, int):
            print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
