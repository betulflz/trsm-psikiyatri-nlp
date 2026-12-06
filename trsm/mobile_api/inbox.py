"""Hemşire raporlarını doktor onayına taşır; onaylanan belgeler ortak kayıt yolunu kullanır."""
import json
import uuid
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from trsm.mobile_api.assignment import apply_appointment, can_view_patient, current_doctor, doctor_name
from trsm.mobile_api.audit import log_action
from trsm.mobile_api.errors import RecordError
from trsm.mobile_api.nurse_access import has_access, mask_display_name
from trsm.mobile_api.report_record import _clean_pages, _validate, save_report


def submit(conn, body, user, today):
    data = _validate(conn, body, today)
    role, uid, patient_id = user["rol"], user["id"], data["hasta_id"]
    if role == "hemsire" and not has_access(conn, uid, patient_id, datetime.now(timezone.utc)):
        raise RecordError("erisim_yok", "Bu hasta için erişim süreniz yok.")
    if role == "doktor" and not can_view_patient(conn, user, patient_id):
        return {"hata": "Rapor kaydedilemedi.", "kod": "dosya_yok"}, 404
    apply_appointment(conn, patient_id, user, today)
    if role == "doktor":
        result = save_report(conn, body, uid, today)
        return result, 200 if result["tekrar"] else 201
    cleaned, _ = _clean_pages(conn, patient_id, data["sayfalar"])
    row = conn.execute(
        """INSERT INTO bekleyen_rapor (hasta_id,gonderen_kullanici_id,istek_kimligi,form_kodu,onerilen_form_kodu,rapor_tarihi,sayfalar,gonderme_zamani)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (gonderen_kullanici_id,istek_kimligi) DO NOTHING RETURNING id""",
        (patient_id, uid, data["istek_kimligi"], data["form_kodu"], data["onerilen_form_kodu"],
         data["rapor_tarihi"], Jsonb(cleaned), datetime.now(timezone.utc).isoformat(timespec="seconds")),
    ).fetchone()
    created = row is not None
    if created:
        pending_id = row[0]
    else:
        existing = conn.execute(
            "SELECT id,hasta_id,form_kodu,durum FROM bekleyen_rapor WHERE gonderen_kullanici_id=%s AND istek_kimligi=%s",
            (uid, data["istek_kimligi"]),
        ).fetchone()
        if existing is None:
            raise RecordError("istek_cakismasi", "İstek kimliği kullanılamıyor; yeni bir kimlikle tekrar deneyin.")
        pending_id, existing_patient, existing_code, existing_status = existing
        if existing_patient != patient_id or existing_code != data["form_kodu"]:
            raise RecordError("istek_cakismasi", "Bu istek kimliği başka bir rapor için kullanılmış; yeni bir kimlikle tekrar deneyin.")
        if existing_status != "bekliyor":
            raise RecordError("zaten_karar_verildi", "Bu rapor için zaten karar verilmiş.")
    log_action(conn, uid, "rapor_gonderdi", patient_id)
    conn.commit()
    return {"durum": "bekliyor", "bekleyen_id": pending_id, "doktor": doctor_name(conn, current_doctor(conn, patient_id))}, 202 if created else 200


def list_for_doctor(conn, doktor_id):
    rows = conn.execute(
        """SELECT b.id,b.hasta_id,COALESCE(h.ad_soyad,h.dosya_adi),b.form_kodu,f.ad,b.rapor_tarihi,k.ad_soyad,
                  jsonb_array_length(b.sayfalar),b.gonderme_zamani
           FROM bekleyen_rapor b JOIN hasta h ON h.id=b.hasta_id JOIN kullanici k ON k.id=b.gonderen_kullanici_id
           LEFT JOIN form_turu f ON f.kod=b.form_kodu JOIN hasta_doktor d ON d.hasta_id=b.hasta_id AND d.bitis IS NULL AND d.doktor_id=%s
           WHERE b.durum='bekliyor' ORDER BY b.gonderme_zamani""", (doktor_id,)
    ).fetchall()
    return [dict(zip(("id","hasta_id","hasta_adi","form_kodu","form_adi","rapor_tarihi","gonderen","sayfa_sayisi","gonderme_zamani"), r)) for r in rows]


def get_for_doctor(conn, doktor_id, pending_id):
    row = conn.execute(
        """SELECT b.id,b.hasta_id,COALESCE(h.ad_soyad,h.dosya_adi),b.form_kodu,f.ad,b.rapor_tarihi,k.ad_soyad,
                  jsonb_array_length(b.sayfalar),b.gonderme_zamani,b.sayfalar,b.onerilen_form_kodu,b.durum
           FROM bekleyen_rapor b JOIN hasta h ON h.id=b.hasta_id JOIN kullanici k ON k.id=b.gonderen_kullanici_id
           LEFT JOIN form_turu f ON f.kod=b.form_kodu JOIN hasta_doktor d ON d.hasta_id=b.hasta_id AND d.bitis IS NULL AND d.doktor_id=%s
           WHERE b.id=%s AND b.durum='bekliyor'""", (doktor_id,pending_id)
    ).fetchone()
    if not row: return None
    keys=("id","hasta_id","hasta_adi","form_kodu","form_adi","rapor_tarihi","gonderen","sayfa_sayisi","gonderme_zamani","sayfalar","onerilen_form_kodu","durum")
    return dict(zip(keys,row))


def approve(conn, doctor, pending_id, body, today):
    if not isinstance(body, dict):
        body = {}
    row=conn.execute("SELECT hasta_id,gonderen_kullanici_id,istek_kimligi,form_kodu,onerilen_form_kodu,rapor_tarihi,sayfalar,durum FROM bekleyen_rapor WHERE id=%s FOR UPDATE",(pending_id,)).fetchone()
    if not row or not can_view_patient(conn,doctor,row[0]): return None
    patient,sender,key,code,suggested,report_date,pages,status=row
    if status != "bekliyor": raise RecordError("zaten_karar_verildi","Bu rapor için karar verilmiş.")
    payload={"istek_kimligi":f"onay-{uuid.uuid4().hex}","hasta_id":patient,"form_kodu":body.get("form_kodu",code),"onerilen_form_kodu":suggested,"rapor_tarihi":body.get("rapor_tarihi",report_date),"sayfalar":body.get("sayfalar",pages),"kimlik_onayi":body.get("kimlik_onayi") is True}
    def finalize(cur, belge_id):
        cur.execute("UPDATE bekleyen_rapor SET durum='onaylandi',belge_id=%s,karar_veren_kullanici_id=%s,karar_zamani=%s,sayfalar='[]'::jsonb WHERE id=%s",(belge_id,doctor["id"],datetime.now(timezone.utc).isoformat(timespec="seconds"),pending_id))
        log_action(conn,doctor["id"],"rapor_onayladi",patient)
    return save_report(conn,payload,doctor["id"],today,gonderen_kullanici_id=sender,before_commit=finalize)


def reject(conn, doctor, pending_id):
    row=conn.execute("SELECT hasta_id,durum FROM bekleyen_rapor WHERE id=%s FOR UPDATE",(pending_id,)).fetchone()
    if not row or not can_view_patient(conn,doctor,row[0]): return None
    if row[1] != "bekliyor": raise RecordError("zaten_karar_verildi","Bu rapor için karar verilmiş.")
    conn.execute("UPDATE bekleyen_rapor SET durum='reddedildi',sayfalar='[]'::jsonb,karar_veren_kullanici_id=%s,karar_zamani=%s WHERE id=%s",(doctor["id"],datetime.now(timezone.utc).isoformat(timespec="seconds"),pending_id))
    log_action(conn,doctor["id"],"rapor_reddetti",row[0]); conn.commit(); return True


def list_sent(conn, nurse_id, now):
    since = (now - timedelta(hours=8)).isoformat(timespec="seconds")
    rows = conn.execute(
        """SELECT b.id, COALESCE(h.ad_soyad,h.dosya_adi), b.form_kodu, b.durum, b.gonderme_zamani
           FROM bekleyen_rapor b JOIN hasta h ON h.id=b.hasta_id
           WHERE b.gonderen_kullanici_id=%s AND b.gonderme_zamani >= %s
           ORDER BY b.gonderme_zamani DESC""",
        (nurse_id, since),
    ).fetchall()
    return [dict(zip(("id", "hasta_adi", "form_kodu", "durum", "gonderme_zamani"),
                     (r[0], mask_display_name(r[1]), *r[2:]))) for r in rows]
