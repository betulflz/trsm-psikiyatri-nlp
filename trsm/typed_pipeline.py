"""Tür bazlı veritabanını sıfırdan kuran pipeline.

Sıra: dolu hedef reddi → şema → Excel → tür bazlı yükleme → manuel demografi →
eski veritabanından kullanıcı/anonim kayıt → ilaç ve semptom çıkarımı.
Eski (`legacy`) veritabanına yalnızca okuma yapılır.
"""
from .data_loading import load_raw_excel
from .db import create_schema, drop_schema, get_connection
from .drug_dictionary import load_drug_dictionary, load_drug_dictionary_into_db
from .drug_matching import build_surface_form_index
from .legacy_copy import copy_non_excel_data
from .manual_demographic_import import import_manual_demographics
from .medication_pipeline import run_medication_extraction
from .page_types import load_header_codes
from .pipeline import DEFAULT_DRUG_DICTIONARY_PATH, DatabaseNotEmptyError, _has_patient_data
from .symptom_pipeline import run_symptom_extraction
from .typed_loading import load_typed_database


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
    if legacy_database_url and legacy_database_url == database_url:
        raise ValueError("Eski ve yeni veritabanı adresi aynı olamaz; eski veritabanı korunur.")

    conn = get_connection(database_url)
    try:
        if _has_patient_data(conn) and not overwrite:
            raise DatabaseNotEmptyError(
                "Hedef veritabanında zaten hasta kaydı var. Yalnızca bu veritabanını silip "
                "yeniden kurmak için overwrite=True (komut satırında --overwrite) kullanın."
            )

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

        if legacy_database_url:
            legacy = get_connection(legacy_database_url)
            try:
                report.update(copy_non_excel_data(legacy, conn))
            finally:
                legacy.close()

        drug_dictionary = load_drug_dictionary(DEFAULT_DRUG_DICTIONARY_PATH)
        load_drug_dictionary_into_db(conn, drug_dictionary)
        surface_form_index = build_surface_form_index(drug_dictionary)
        run_medication_extraction(conn, surface_form_index)
        run_symptom_extraction(conn, model=symptom_model, surface_form_index=surface_form_index)

        report["ilac_kullanimi"] = conn.execute("SELECT COUNT(*) FROM ilac_kullanimi").fetchone()[0]
        report["semptom_kaydi"] = conn.execute("SELECT COUNT(*) FROM semptom_kaydi").fetchone()[0]
        return report
    finally:
        conn.close()
