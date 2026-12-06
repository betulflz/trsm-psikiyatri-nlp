"""Excel'den gelmeyen verileri (mobil hesaplar, anonim kayıtlar) eski veritabanından yenisine taşır.

Kaynak bağlantıya yalnızca okuma yapılır. İkinci kez çalıştırmak çoğaltma yapmaz:
var olan kullanıcı adı ve var olan `ANON-…` hastası atlanır.
"""


def _columns(conn, table):
    rows = conn.execute(
        """SELECT column_name FROM information_schema.columns
           WHERE table_schema = current_schema() AND table_name = %s AND column_name <> 'id'
           ORDER BY ordinal_position""",
        (table,),
    ).fetchall()
    return [row[0] for row in rows]


def _copy_row(dst, table, columns, values):
    placeholders = ", ".join(["%s"] * len(columns))
    return dst.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) RETURNING id", values
    ).fetchone()[0]


def copy_non_excel_data(src_conn, dst_conn):
    report = {"kullanici": 0, "anon_hasta": 0, "anon_ziyaret": 0, "anon_ilac": 0, "anon_semptom": 0}

    user_columns = _columns(src_conn, "kullanici")
    for row in src_conn.execute(f"SELECT {', '.join(user_columns)} FROM kullanici ORDER BY id").fetchall():
        name = row[user_columns.index("kullanici_adi")]
        if dst_conn.execute("SELECT 1 FROM kullanici WHERE kullanici_adi = %s", (name,)).fetchone():
            continue
        _copy_row(dst_conn, "kullanici", user_columns, row)
        report["kullanici"] += 1

    patient_columns = _columns(src_conn, "hasta")
    visit_columns = _columns(src_conn, "ziyaret")
    drug_columns = [c for c in _columns(src_conn, "ilac_kullanimi") if c != "ziyaret_id"]
    symptom_columns = [c for c in _columns(src_conn, "semptom_kaydi") if c != "ziyaret_id"]
    patients = src_conn.execute(
        f"SELECT id, {', '.join(patient_columns)} FROM hasta WHERE dosya_adi LIKE 'ANON-%%' ORDER BY id"
    ).fetchall()
    for old_patient_id, *patient_values in patients:
        name = patient_values[patient_columns.index("dosya_adi")]
        if dst_conn.execute("SELECT 1 FROM hasta WHERE dosya_adi = %s", (name,)).fetchone():
            continue
        new_patient_id = _copy_row(dst_conn, "hasta", patient_columns, patient_values)
        report["anon_hasta"] += 1
        visits = src_conn.execute(
            f"SELECT id, {', '.join(visit_columns)} FROM ziyaret WHERE hasta_id = %s ORDER BY id",
            (old_patient_id,),
        ).fetchall()
        for old_visit_id, *visit_values in visits:
            visit_values[visit_columns.index("hasta_id")] = new_patient_id
            new_visit_id = _copy_row(dst_conn, "ziyaret", visit_columns, visit_values)
            report["anon_ziyaret"] += 1
            for table, columns, key in (
                ("ilac_kullanimi", drug_columns, "anon_ilac"),
                ("semptom_kaydi", symptom_columns, "anon_semptom"),
            ):
                rows = src_conn.execute(
                    f"SELECT {', '.join(columns)} FROM {table} WHERE ziyaret_id = %s ORDER BY id",
                    (old_visit_id,),
                ).fetchall()
                for values in rows:
                    _copy_row(dst_conn, table, [*columns, "ziyaret_id"], [*values, new_visit_id])
                    report[key] += 1
    dst_conn.commit()
    return report


def _has_mobile_belge_column(conn):
    from trsm.db import table_columns, table_exists

    return table_exists(conn, "belge") and "kaynak" in table_columns(conn, "belge")


def _target_patient(src_conn, dst_conn, old_patient_id, report):
    """Mobil hastayı (`mobil:` etiketli) kopyalar; arşiv hastasını hedefte aynı `dosya_adi` ile bulur."""
    columns = _columns(src_conn, "hasta")
    values = src_conn.execute(
        f"SELECT {', '.join(columns)} FROM hasta WHERE id = %s", (old_patient_id,)
    ).fetchone()
    label = values[columns.index("dosya_adi")]
    found = dst_conn.execute("SELECT id FROM hasta WHERE dosya_adi = %s", (label,)).fetchone()
    if found:
        return found[0]
    if not label.startswith("mobil:"):
        return None  # arşiv hastası yeni kurulumda yok
    report["mobil_hasta"] += 1
    return _copy_row(dst_conn, "hasta", columns, values)


def _report_pages(src_conn, belge_id, form_code):
    """Kaynak `ham_satir`'dan sayfa metinlerini yeniden kurar.

    Klinik formlarda (005/001) ziyaret tarihi satırdan ayrılıp `ham_satir.tarih`'te durur;
    metin yeniden ayrıştırılınca ziyaretler ve tarihleri aynı çıksın diye satırın başına
    `GG.AA.YYYY` olarak geri eklenir. Diğer türlerde tarih metnin içinde kalmıştır.
    """
    from trsm.document_writer import CLINICAL_FORMS

    pages = {}
    for page_no, tarih, sol, sag in src_conn.execute(
        """SELECT s.sayfa_no, h.tarih, h.sol_metin, h.sag_metin FROM belge_sayfa s
           LEFT JOIN ham_satir h ON h.belge_sayfa_id = s.id
           WHERE s.belge_id = %s ORDER BY s.sayfa_no, h.sira""",
        (belge_id,),
    ):
        lines = pages.setdefault(page_no, [])
        line = " ".join(part for part in (sol, sag) if part)
        if not line:
            continue
        if form_code in CLINICAL_FORMS and tarih and len(tarih) == 10 and tarih[4] == "-":
            line = f"{tarih[8:10]}.{tarih[5:7]}.{tarih[0:4]} {line}"
        lines.append(line)
    return ["\n".join(lines) for _, lines in sorted(pages.items())]


def copy_mobile_reports(src_conn, dst_conn):
    """Kaynaktaki mobil raporları hedefte güncel ayrıştırıcılarla YENİDEN üretir.

    Metin kaynakta zaten kimliksizleştirilmiştir (`ham_satir`); tür tabloları, ziyaret, ilaç ve
    semptom satırları `_write_report` ile yeniden yazılır. Kaynakta `belge.kaynak` yoksa (eski
    `trsm`) hiçbir şey yapılmaz. İkinci kez çalıştırmak çoğaltmaz (kullanıcı + istek kimliği).
    Kullanıcılar önce `copy_non_excel_data` ile taşınmış olmalıdır.
    """
    from trsm.drug_matching import build_surface_form_index_from_db
    from trsm.mobile_api.report_record import _write_report

    report = {"mobil_hasta": 0, "mobil_belge": 0, "mobil_belge_hastasiz": 0}
    if not _has_mobile_belge_column(src_conn):
        return report
    # Raporu olmayan mobil hastalar da taşınır (doktorun kaydettiği hasta kaybolmaz).
    for (old_patient,) in src_conn.execute(
        "SELECT id FROM hasta WHERE dosya_adi LIKE 'mobil:%' ORDER BY id"
    ).fetchall():
        _target_patient(src_conn, dst_conn, old_patient, report)
    rows = src_conn.execute(
        """SELECT b.id, b.hasta_id, b.form_kodu, b.onerilen_form_kodu, b.tarih, b.istek_kimligi,
                  b.kayit_zamani, k.kullanici_adi
           FROM belge b JOIN kullanici k ON k.id = b.kaydeden_kullanici_id
           WHERE b.kaynak = 'mobil' ORDER BY b.id"""
    ).fetchall()
    if not rows:
        return report
    surface_forms = build_surface_form_index_from_db(dst_conn)
    cur = dst_conn.cursor()
    for belge_id, old_patient, form_code, suggested, tarih, key, saved_at, user_name in rows:
        user = dst_conn.execute("SELECT id FROM kullanici WHERE kullanici_adi = %s", (user_name,)).fetchone()
        if user is None:
            raise ValueError("Mobil raporun kaydedeni hedefte yok; önce kullanıcılar taşınmalı.")
        if dst_conn.execute(
            "SELECT 1 FROM belge WHERE kaydeden_kullanici_id = %s AND istek_kimligi = %s", (user[0], key)
        ).fetchone():
            continue
        hasta_id = _target_patient(src_conn, dst_conn, old_patient, report)
        if hasta_id is None:
            report["mobil_belge_hastasiz"] += 1
            continue
        pages = _report_pages(src_conn, belge_id, form_code)
        _write_report(
            cur, hasta_id=hasta_id, form_kodu=form_code, onerilen_form_kodu=suggested,
            rapor_tarihi=tarih, sayfalar=pages, kaydeden_kullanici_id=user[0], istek_kimligi=key,
            kayit_zamani=saved_at, surface_forms=surface_forms,
        )
        report["mobil_belge"] += 1
    dst_conn.commit()
    return report
