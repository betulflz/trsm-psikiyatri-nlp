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
