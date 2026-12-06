import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from trsm.db import get_connection
from trsm.db_compare import compare_counts


def main():
    parser = argparse.ArgumentParser(description="Eski ve yeni veritabanının kayıt sayılarını karşılaştırır")
    parser.add_argument("--old", required=True, help="Eski PostgreSQL adresi")
    parser.add_argument("--new", required=True, help="Yeni PostgreSQL adresi")
    args = parser.parse_args()

    with get_connection(args.old) as old, get_connection(args.new) as new:
        rows = compare_counts(old, new)
    show = lambda value: "-" if value is None else str(value)
    print("ad | eski | yeni")
    for name, old_count, new_count in rows:
        print(f"{name} | {show(old_count)} | {show(new_count)}")


if __name__ == "__main__":
    main()
