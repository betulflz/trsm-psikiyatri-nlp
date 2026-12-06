"""Tür bazlı veritabanını sıfırdan kuran pipeline.

Sıra: dolu hedef reddi → şema → Excel → tür bazlı yükleme → manuel demografi →
eski veritabanından kullanıcı/anonim kayıt → ilaç ve semptom çıkarımı.
Eski (`legacy`) veritabanına yalnızca okuma yapılır.
"""
from .data_loading import load_raw_excel
from .db import SCHEMA_TABLES, create_schema, drop_schema, get_connection, table_exists
from .drug_dictionary import load_drug_dictionary, load_drug_dictionary_into_db
from .drug_matching import build_surface_form_index
from .legacy_copy import copy_mobile_reports, copy_non_excel_data
from .manual_demographic_import import import_manual_demographics
from .medication_pipeline import run_medication_extraction
from .page_types import load_header_codes
from .patient_consolidation import build_document_folder_map
from .pipeline import DEFAULT_DRUG_DICTIONARY_PATH, DatabaseNotEmptyError
from .symptom_pipeline import run_symptom_extraction
from .typed_loading import load_typed_database


# create_schema ile her zaman gelen sabit tohum tabloları "dolu veri" sayılmaz.
_SEED_TABLES = frozenset({"form_turu", "risk_sorusu"})


def _non_empty_tables(conn):
    """drop_schema'nın sileceği tablolardan içinde satır olanların adları."""
    return [
        table for table in SCHEMA_TABLES
        if table not in _SEED_TABLES
        and table_exists(conn, table)
        and conn.execute(f"SELECT EXISTS (SELECT 1 FROM {table})").fetchone()[0]
    ]


def _has_anon_patients(conn):
    return table_exists(conn, "hasta") and conn.execute(
        "SELECT EXISTS (SELECT 1 FROM hasta WHERE dosya_adi LIKE 'ANON-%%')"
    ).fetchone()[0]


def _database_identity(conn):
    """Bağlantının gerçekte hangi kümede/veritabanında/şemada olduğu (adres yazımından bağımsız).

    Küme kimliği okunamazsa çalışma durur (fail-closed): yanlış veritabanını silmektense reddet.
    """
    try:
        cluster = conn.execute("SELECT system_identifier FROM pg_control_system()").fetchone()[0]
    except Exception:
        conn.rollback()
        raise ValueError(
            "Veritabanı kimliği doğrulanamadı (pg_control_system okunamıyor); yıkıcı işlem reddedildi."
        ) from None
    # drop_schema'nın vuracağı hedef: veritabanı + arama yolundaki İLK şema. Tüm arama yolu
    # oturumdan oturuma değişebilir, bu yüzden kimliğe katılmaz.
    database, schema = conn.execute("SELECT current_database(), current_schema()").fetchone()
    conn.rollback()
    return cluster, database, schema


def run_typed_pipeline(
    excel_path,
    header_csv,
    source_roots,
    database_url,
    manual_demographics_path=None,
    legacy_database_url=None,
    symptom_model=None,
    overwrite=False,
):
    if not database_url:
        # Yıkıcı bir işlem: hedef, ortam değişkeninden tahmin edilmez.
        raise ValueError("Hedef veritabanı adresi açıkça verilmelidir.")
    if legacy_database_url and legacy_database_url == database_url:
        raise ValueError("Eski ve yeni veritabanı adresi aynı olamaz; eski veritabanı korunur.")

    conn = get_connection(database_url)
    legacy = None
    try:
        if legacy_database_url:
            legacy = get_connection(legacy_database_url)
            if _database_identity(legacy) == _database_identity(conn):
                raise ValueError(
                    "Eski ve yeni adres aynı veritabanına çıkıyor; eski veritabanı korunur."
                )
            legacy.read_only = True

        filled = _non_empty_tables(conn)
        if overwrite and legacy is None and (
            ("kullanici" in filled) or _has_anon_patients(conn)
        ):
            raise ValueError(
                "Hedefte kullanıcı hesabı ya da ANON kayıtları var; bunlar Excel'den üretilemez. "
                "Silmeden önce --legacy-database-url ile taşınacakları eski veritabanını verin."
            )
        if filled and not overwrite:
            raise DatabaseNotEmptyError(
                "Hedef veritabanında zaten veri var (dolu tablolar: "
                + ", ".join(filled)
                + "). Yalnızca bu veritabanını silip yeniden kurmak için overwrite=True "
                "(komut satırında --overwrite) kullanın."
            )

        # Girdi, hedef silinmeden ÖNCE doğrulanır. Hata mesajı hasta/PDF adı taşımaz (KVKK).
        try:
            build_document_folder_map(source_roots)
        except ValueError:
            raise ValueError(
                "Bir PDF adı birden fazla kişi klasöründe bulundu; ayrıntı KVKK nedeniyle gizlendi. "
                "Hedef veritabanına dokunulmadı."
            ) from None
        df = load_raw_excel(excel_path)
        header_codes = load_header_codes(header_csv)

        drop_schema(conn)
        create_schema(conn)
        report = dict(load_typed_database(conn, df, header_codes, source_roots))

        if manual_demographics_path:
            manual = import_manual_demographics(conn, manual_demographics_path, source_roots)
            report.update({
                f"manuel_demografi_{name}": value
                for name, value in manual.items()
                if isinstance(value, int)
            })


        drug_dictionary = load_drug_dictionary(DEFAULT_DRUG_DICTIONARY_PATH)
        load_drug_dictionary_into_db(conn, drug_dictionary)
        surface_form_index = build_surface_form_index(drug_dictionary)
        run_medication_extraction(conn, surface_form_index)
        run_symptom_extraction(conn, model=symptom_model, surface_form_index=surface_form_index)

        # ANON kayıtları kendi ilaç/semptom satırlarıyla gelir; çıkarım bittikten SONRA
        # kopyalanır ki çıkarım onları ikinci kez işlemesin.
        if legacy is not None:
            report.update(copy_non_excel_data(legacy, conn))
            # Mobil raporlar kendi ziyaret/ilaç/semptom satırlarını yazar; çıkarımdan SONRA gelir.
            report.update(copy_mobile_reports(legacy, conn))

        report["ilac_kullanimi"] = conn.execute("SELECT COUNT(*) FROM ilac_kullanimi").fetchone()[0]
        report["semptom_kaydi"] = conn.execute("SELECT COUNT(*) FROM semptom_kaydi").fetchone()[0]
        return report
    finally:
        if legacy is not None:
            legacy.close()
        conn.close()
