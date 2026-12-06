"""Atama ve hemşire raporu akışını yalnızca trsm_test'te uçtan uca dener."""
import argparse
import uuid
from contextlib import closing
from datetime import date
from urllib.parse import quote, urlsplit

from flask import Flask

from trsm.db import create_schema, get_connection
from trsm.mobile_api import create_mobile_blueprint
from trsm.mobile_api.blueprint import clinic_today
from trsm.mobile_api.users import ensure_user

SECRET = "smoke-assignment-local-only"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args()
    if urlsplit(args.database_url).path.rstrip("/").split("/")[-1] != "trsm_test":
        parser.error("Yalnız trsm_test veritabanı kabul edilir.")
    schema = "smoke_" + uuid.uuid4().hex[:12]
    with closing(get_connection(args.database_url, autocommit=True)) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
    separator = "&" if "?" in args.database_url else "?"
    url = f"{args.database_url}{separator}options={quote(f'-csearch_path={schema}') }"
    with closing(get_connection(url)) as conn:
        create_schema(conn)
        for username, label, role in (("doktor1", "Demo Doktor", "doktor"), ("doktor2", "İkinci Doktor", "doktor"),
                                      ("hemsire", "Demo Hemşire", "hemsire"), ("admin", "Demo Admin", "admin")):
            ensure_user(conn, username, label, role, "smoke-test-pass")
        conn.execute("UPDATE kullanici SET randevu_adi='Demo Doktor' WHERE kullanici_adi='doktor1'")
        conn.commit()
    app = Flask(__name__)
    app.register_blueprint(create_mobile_blueprint(url, SECRET))
    client = app.test_client()

    def login(username):
        response = client.post("/api/m/giris", json={"kullanici_adi": username, "sifre": "smoke-test-pass"})
        if response.status_code != 200:
            raise RuntimeError(f"login failed: {response.status_code}")
        return {"Authorization": "Bearer " + response.get_json()["token"]}

    admin, nurse, doctor, other = map(login, ("admin", "hemsire", "doktor1", "doktor2"))
    today = clinic_today().isoformat()
    csv = f"Randevu Tarihi;Hasta Adı Soyadı;Doğum Tarihi;Hekim\n{today};Smoke Örnek;1980-02-01;Demo Doktor\n".encode()
    upload = client.post("/api/m/randevular", data={"dosya": ( __import__("io").BytesIO(csv), "randevu.csv")}, headers=admin, content_type="multipart/form-data")
    patient = client.post("/api/m/hastalar", json={"ad_soyad":"Smoke Örnek","dogum_tarihi":"1980-02-01","cinsiyet":"Kadın"}, headers=nurse)
    patient_id = patient.get_json().get("id")
    report = client.post("/api/m/raporlar", json={"istek_kimligi":"smoke-0001","hasta_id":patient_id,"form_kodu":"DIGER","sayfalar":["Smoke test rapor metni"],"rapor_tarihi":today,"kimlik_onayi":True}, headers=nurse)
    pending_id = report.get_json().get("bekleyen_id")
    approval = client.post(f"/api/m/gelen-kutusu/{pending_id}/onayla", json={"kimlik_onayi":True}, headers=doctor)
    denied = client.get(f"/api/m/hastalar/{patient_id}", headers=other)
    statuses = (upload.status_code, patient.status_code, report.status_code, approval.status_code, denied.status_code)
    print(" ".join(map(str, statuses)))
    if statuses != (200, 201, 202, 201, 404):
        raise SystemExit("Beklenmeyen smoke sonucu")


if __name__ == "__main__":
    main()
