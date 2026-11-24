# Hasta–Doktor Ataması ve Hemşire Yetki Penceresi Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Hasta, günlük randevu listesinden otomatik olarak doktoruna bağlansın. Doktor yalnız kendi hastalarını görsün. Hemşire raporu yalnız 8 saatlik yetki penceresindeki hastalar için gönderebilsin ve rapor doktorun gelen kutusuna, onaya düşsün.

**Architecture:** Yeni sunucu mantığı üç modüle ayrılır: `assignment.py` (randevu → doktor ataması ve görünürlük), `nurse_access.py` (hemşire yetki penceresi), `inbox.py` (bekleyen rapor, onay, red). Randevu dosyasının okunması saf bir fonksiyondur (`appointment_file.py`) ve veritabanına dokunmaz. Şema değişiklikleri bugünkü gibi `trsm/schema.sql`'e idempotent eklenir. Yetki her istekte veritabanından okunur. Token'da yalnız `uid` ve `sv` (oturum sürümü) bulunur.

**Tech Stack:** Python 3.12 + uv, Flask, psycopg 3, PostgreSQL 16, openpyxl (zaten bağımlılık); Expo/React Native + TypeScript, jest; yeni mobil bağımlılık `expo-document-picker`.

**Spec:** `docs/superpowers/specs/2026-11-24-hasta-doktor-atama-design.md`

## Global Constraints

- Gerçek hasta verisi okunmaz ve yazdırılmaz (CLAUDE.md). Bütün testler `trsm_test`'te ve **sahte** ad ve randevu dosyalarıyla çalışır. Duman testi yerel `trsm_v2`'de yalnız sayılarla ve salt-okunur sorgularla yapılır.
- Arşiv verisi (`belge.kaynak = 'excel'`) değişmez. `run_typed_pipeline.py` testleri geçmeye devam eder.
- Hemşire erişim süresi ve hemşire token ömrü **8 saat**. Doktor ve admin token ömrü **12 saat**.
- Hemşire arama sınırı: hemşire başına **10 dakikada 20** arama. Aşılırsa 429 `arama_siniri`.
- Randevu satırları **2 gün** sonra silinir. Eşleştirme penceresi bugün ve dün (Türkiye günü, `clinic_today`).
- Randevu dosyası en fazla **5 MB** ve **5000** veri satırı olabilir. Başlık satırı ilk **15** satırda aranır.
- Başka bir doktorun hastası ve başka bir doktorun bekleyen raporu için **404** döner, 403 dönmez. Hemşirenin erişimi olmayan hasta için 403 `erisim_yok`.
- Hata iletileri, yanıtlar (yalnız hemşire/doktor için gereken ad hariç), iz kaydı ve günlük (log) **hasta adı ve rapor metni içermez**. Hemşireye giden adlar her zaman kısmen gizlidir.
- Onay sırasında `save_report` için kullanılan istek kimliği `onay-<bekleyen_id 8 haneli>`, örn. `onay-00000012` (bugünkü `[A-Za-z0-9-]{8,64}` kuralına uyar).
- Kişi düzeyindeki demo analizleri varsayılan olarak doktorun kendi hastalarıyla süzülür. `TRSM_KISI_ANALIZI_TUMU=1` olunca süzülmez.
- Hata kodları (yanıttaki `kod`): `erisim_yok`, `arama_siniri`, `baslik_bulunamadi`, `dosya_buyuk`, `dosya_gecersiz`, `doktor_gecersiz`, `zaten_karar_verildi`.
- Test komutu: `uv run pytest -q` (şu an 448 geçiyor). Mobil: `cd mobile && npx jest` ve `npx tsc --noEmit`.
- Commit sonu: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- **Hemşirenin istekte `doktor_id`, `gonderen_kullanici_id` ya da `durum` göndermesi.** Sistem bunları yok saymalı: rapor yine hastanın o anki doktoruna gitmeli. (Task 8 testi `test_hemsire_govdedeki_doktor_id_yok_sayilir`)
- **Doktorun başka bir doktorun hastasına adres çubuğundan id yazarak erişmeye çalışması.** Bütün hasta uç noktalarında (`/hastalar/<id>`, `/notlar`, `/belgeler`, `/belgeler/<id>`, gelen kutusu) 404 dönmeli. (Task 6 testi `test_baska_doktorun_hastasi_her_uc_noktada_404`, parametreli)
- **Doktorun aynı bekleyen raporu iki kez onaylaması (çift dokunma) ya da onayla/reddet'in yarışması.** Tek belge oluşmalı. İkinci karar `zaten_karar_verildi` (409) almalı. (Task 8 testi `test_iki_kez_onay_tek_belge`, `test_onaydan_sonra_red_409`)
- **Randevu dosyasında Türkçe büyük harfli ad ("İSMAİL IŞIK") ile mobilde küçük harfle açılan hastanın ("ismail ışık") eşleşmesi.** Eşleşmeli. (Task 4 testi `test_buyuk_harfli_randevu_adi_eslesir`)
- **Hemşirenin çıkış yaptıktan sonra eski token'ı tekrar kullanması.** 401 dönmeli. Erişim satırları kapanmalı. (Task 2 testi `test_cikistan_sonra_eski_token_401`)

---

### Task 1: Şema

**Files:**
- Modify: `trsm/schema.sql` (dosyanın sonuna)
- Test: `tests/test_assignment_schema.py` (yeni)

**Interfaces:**
- Produces (tablolar ve sütunlar spec §4.2, §4.3, §6.1, §7.1, §8'deki tanımlarla birebir aynı):
  - Tablolar: `randevu`, `hasta_doktor` (+ kısmi tekil indeks `hasta_doktor_gecerli`), `hemsire_erisim` (+ `idx_hemsire_erisim`), `bekleyen_rapor`, `islem_kaydi (id, kullanici_id INTEGER REFERENCES kullanici(id), islem TEXT NOT NULL, hasta_id INTEGER REFERENCES hasta(id), ayrinti JSONB, zaman TEXT NOT NULL)`.
  - Sütunlar: `kullanici.randevu_adi TEXT UNIQUE`, `kullanici.oturum_surumu INTEGER NOT NULL DEFAULT 0`, `belge.gonderen_kullanici_id INTEGER REFERENCES kullanici(id)`.
  - Ek indeksler: `idx_hasta_doktor_doktor ON hasta_doktor (doktor_id) WHERE bitis IS NULL`, `idx_bekleyen_hasta ON bekleyen_rapor (hasta_id) WHERE durum = 'bekliyor'`.
  - `CREATE TABLE` sırası FK bağımlılığına göre: `randevu` `hasta_doktor`'dan önce gelmeli.

- [ ] **Step 1: Failing tests** in `tests/test_assignment_schema.py` (`fresh_connection()` + `create_schema`):
  - `test_yeni_tablolar_ve_sutunlar_var`: beş tablonun var olduğu, `kullanici` sütunlarında `randevu_adi` ve `oturum_surumu`, `belge` sütunlarında `gonderen_kullanici_id` bulunduğu.
  - `test_hastanin_tek_gecerli_doktoru_olur`: aynı `hasta_id` için `bitis IS NULL` iki satır → `UniqueViolation`; biri `bitis` doluysa sorun çıkmaz.
  - `test_atama_sekli_ve_durum_kisitlari`: `atama_sekli='uydurma'` → `CheckViolation`; `bekleyen_rapor.durum='uydurma'` → `CheckViolation`; `hemsire_erisim.neden='uydurma'` → `CheckViolation`.
  - `test_ayni_gonderen_ayni_istek_tek_bekleyen`: `(gonderen_kullanici_id, istek_kimligi)` ikinci kez → `UniqueViolation`.
  - `test_sema_iki_kez_uygulanabilir`: `create_schema` iki kez çalıştırıldığında hata vermez; var olan kullanıcı için `oturum_surumu = 0` döner.
- [ ] **Step 2:** `uv run pytest tests/test_assignment_schema.py -q` → FAIL.
- [ ] **Step 3:** Ekle: `trsm/schema.sql` (`CREATE TABLE IF NOT EXISTS`, `ALTER TABLE … ADD COLUMN IF NOT EXISTS`).
- [ ] **Step 4:** `uv run pytest -q` → hepsi PASS (448 + yeni).
- [ ] **Step 5: Commit** `feat: hasta-doktor ataması, hemşire erişimi ve gelen kutusu şeması`

### Task 2: Oturum sürümü, çıkış, rol bazlı token ömrü, iz kaydı

**Files:**
- Create: `trsm/mobile_api/audit.py`
- Modify: `trsm/mobile_api/auth.py`, `trsm/mobile_api/users.py`, `trsm/mobile_api/blueprint.py` (`requires`, `login`, yeni `/cikis`)
- Test: `tests/test_mobile_auth_session.py` (yeni), mevcut `tests/test_mobile_endpoints.py` (yalnız token üretimi değişen yerler)

**Interfaces:**
- Produces:
  - `audit.log_action(conn, kullanici_id: int | None, islem: str, hasta_id: int | None = None, ayrinti: dict | None = None) -> None`: yazar, **commit etmez**. `islem` şu kümede olmalıdır, değilse `ValueError`: `{"randevu_yukledi","hasta_acti","hasta_bul","rapor_gonderdi","rapor_onayladi","rapor_reddetti","doktor_atandi","doktor_degistirdi","cikis","oturum_kapatildi"}`.
  - `auth.issue_token(serializer, user_id: int, session_version: int) -> str` (payload `{"uid", "sv"}`).
  - `auth.read_token(serializer, token, max_age=TOKEN_MAX_AGE_SECONDS) -> tuple[int, int, int] | None`: `(uid, sv, verilis_unix_saniyesi)` döndürür. `sv` yoksa (eski token) `None`.
  - `auth.TOKEN_MAX_AGE_HEMSIRE = 8 * 60 * 60`.
  - `users.get_user` ve `authenticate` sözlüğüne `oturum_surumu` ve `randevu_adi` anahtarları eklenir (`_KEYS`).
  - `users.bump_session(conn, user_id) -> None`: `oturum_surumu = oturum_surumu + 1`, commit etmez.
  - `requires`: token `sv` ≠ `user["oturum_surumu"]` → 401. Rol `hemsire` ve token yaşı > `TOKEN_MAX_AGE_HEMSIRE` → 401. Mesajlar bugünkü `oturum_gecersiz` ile aynı.
  - `POST /api/m/cikis` (`requires()`): `bump_session`, kullanıcı hemşireyse açık `hemsire_erisim` satırlarının `bitis` alanını "şimdi" yapar (SQL'i Task 7'de `nurse_access.close_all`'a taşınacak; burada doğrudan `UPDATE` yazılır), `log_action(..., "cikis")`, commit, `{"durum": "ok"}` döner.

- [ ] **Step 1: Failing tests** in `tests/test_mobile_auth_session.py` (ctx fixture `test_mobile_endpoints.py`'deki gibi; `_login` yardımcı fonksiyonunu kopyala):
  - `test_cikistan_sonra_eski_token_401`: doktor giriş yapar → `POST /cikis` 200 → aynı token'la `GET /ben` 401.
  - `test_cikis_hemsire_erisimini_kapatir`: hemşire için elle bir `hemsire_erisim` satırı (`bitis` = şimdi+8 saat) eklenir → `/cikis` → satırın `bitis` değeri ≤ şimdi.
  - `test_hemsire_tokeni_8_saatte_doluyor`: `serializer.dumps` ile 9 saat öncesine tarihlenmiş hemşire token'ı (`itsdangerous` `TimestampSigner.get_timestamp`'i `monkeypatch` ile) → 401. Aynı yaşta doktor token'ı → 200.
  - `test_eski_bicim_token_reddedilir`: `serializer.dumps({"uid": id})` → 401.
  - `test_log_action_bilinmeyen_islem`: `ValueError`.
  - `test_cikis_iz_kaydina_yazilir`: `islem_kaydi` tablosunda `islem='cikis'` satırı 1, `hasta_id` NULL.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Uygula. Mevcut testlerde `issue_token(serializer, id)` çağrıları varsa `issue_token(serializer, id, 0)` yapılır.
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** `feat(mobil): oturum sürümü, çıkış ve hemşire için 8 saatlik token`

### Task 3: Randevu dosyası okuyucusu ve şablon

**Files:**
- Create: `trsm/mobile_api/appointment_file.py`
- Test: `tests/test_appointment_file.py` (yeni). Sahte dosyalar testin içinde `openpyxl` ve `io.BytesIO` ile üretilir, depoya dosya eklenmez.

**Interfaces:**
- Consumes: `trsm.mobile_api.patients._fold_name` (Türkçe katlama + boşluk normalleştirme).
- Produces:
  - `class AppointmentFileError(Exception)` ve özniteliği `code` ∈ {`baslik_bulunamadi`, `dosya_buyuk`, `dosya_gecersiz`}. `baslik_bulunamadi` için `adaylar: list[list[str]]` özniteliği bulunur (ilk 15 satırın boş olmayan hücreleri; yalnız başlık adayı olarak gösterilir).
  - `@dataclass(frozen=True) class AppointmentRow: ad_soyad_katli: str; dogum_tarihi: date | None; doktor_katli: str; tarih: date | None`.
  - `@dataclass class ParseResult: rows: list[AppointmentRow]; bulunan_sutunlar: dict[str, str]; bos_satir: int; hatali_tarih: int; iptal: int`.
  - `parse_appointment_file(data: bytes, filename: str) -> ParseResult`: `.xlsx` (openpyxl `read_only=True, data_only=True`, yalnız ilk sayfa) ya da `.csv`/`.txt`. Diğer uzantılar `dosya_gecersiz`. Boyut > 5 MB ya da veri satırı > 5000 ise `dosya_buyuk`.
  - `fold_doctor_name(value: str) -> str`: unvanları siler, sonra `_fold_name` uygular. Silinen unvanlar (katlanmış biçimde, en uzun önce): `prof dr`, `doc dr`, `dr ogr uyesi`, `uzm dr`, `op dr`, `dr`, `psk`. Noktalar boşluğa çevrilir.
  - `fold_header(value: str) -> str`: `_fold_name` + `.`, `:`, `-`, `_`, `/` karakterlerini boşluğa çevirir.
  - `HEADER_SYNONYMS: dict[str, tuple[str, ...]]`: spec §4.2.1 tablosundaki listeler birebir aynı, **katlanmış** biçimde (`ad_soyad`, `ad`, `soyad`, `doktor`, `dogum_tarihi`, `tarih`, `iptal`). Bir başlık hücresi, katlanmış hali bir eş anlamlıya **tam olarak** eşitse eşlenir. Bir alana ilk eşleşen sütun kazanır.
  - `parse_date(value) -> date | None`: `datetime`/`date`, Excel seri sayısı (`int`/`float`, `1899-12-30` başlangıçlı), `GG.AA.YYYY`, `GG/AA/YYYY`, `GG-AA-YYYY`, `YYYY-AA-GG`; sonunda `SS:DD` ya da `SS:DD:ss` olabilir. Gün her zaman önce okunur.
  - `template_csv() -> bytes` (UTF-8 BOM, `;` ayraç, başlık `Randevu Tarihi;Hasta Adı Soyadı;Doğum Tarihi;Hekim`, 3 sahte satır: `Deneme Örnekoğlu`, `Test Kişioğlu`, `Örnek Sahteoğlu`, doktor `Uzm. Dr. Demo Doktor`) ve `template_xlsx() -> bytes` (aynı içerik).
- Kurallar: Başlık satırı, ilk 15 satırda `ad_soyad` (ya da `ad`+`soyad`) **ve** `doktor` alanlarının eşlendiği ilk satırdır. `tarih` sütunu yoksa `AppointmentRow.tarih = None` (yükleme günü, Task 5'te doldurulur). `iptal` sütununda katlanmış değer `iptal` ya da `gelmedi` içeriyorsa satır atlanır ve `iptal` sayısı artar. Ad ya da doktor hücresi boşsa `bos_satir` artar. `tarih` sütunu var ama okunamıyorsa `hatali_tarih` artar ve satır atlanır. Okunamayan doğum tarihi `None` olur. CSV ayracı ilk satırdaki `;`, `,` ve sekme sayısına göre seçilir. Kodlama önce `utf-8-sig`, `UnicodeDecodeError` olursa `cp1254` denenir. **Eşlenmeyen sütunların değerleri hiçbir nesnede tutulmaz.**

- [ ] **Step 1: Failing tests** in `tests/test_appointment_file.py`:
  - `test_baslik_birinci_satirda_csv_noktali_virgul`: `"Randevu Tarihi;Hasta Adı Soyadı;Doğum Tarihi;Hekim\n24.11.2026 09:30;Deneme Örnekoğlu;01.02.1980;Uzm. Dr. Demo Doktor"` → 1 satır, `ad_soyad_katli == _fold_name("Deneme Örnekoğlu")`, `doktor_katli == _fold_name("Demo Doktor")`, `tarih == date(2026,11,24)`, `dogum_tarihi == date(1980,2,1)`.
  - `test_baslik_besinci_satirda_xlsx`: ilk 4 satırda "XYZ Hastanesi", boş satır ve filtre metni var, başlık 5. satırda: `HASTA ADI` | `SOYADI`… → başlık bulunur.
  - `test_ad_soyad_ayri_sutunlar`: `Adı` + `Soyadı` sütunları → `ad_soyad_katli == _fold_name("Test Kişioğlu")`.
  - `test_unvanli_doktor_adi`: `Prof. Dr. Demo Doktor`, `Doç.Dr. Demo Doktor`, `Dr. Öğr. Üyesi Demo Doktor` → hepsi `fold_doctor_name` sonucu `_fold_name("Demo Doktor")`.
  - `test_excel_tarih_hucresi_ve_seri_sayi`: `datetime(2026,11,24,10,0)` hücresi ve `46350` seri sayısı → `parse_date` beklenen tarih (`46350` → `date(1899,12,30) + timedelta(46350)`).
  - `test_cp1254_kodlamali_csv`: `"Hasta Adı;Hekim\nİsmail Işık;Dr. Demo Doktor".encode("cp1254")` → okunur.
  - `test_tc_ve_telefon_sutunu_saklanmaz`: `TC Kimlik No` = `12345678901`, `Telefon` = `05550000000` sütunları → `repr(result)` içinde bu değerler geçmez, `bulunan_sutunlar` bu başlıkları içermez.
  - `test_iptal_satiri_atlanir`: `Durum` sütununda `İptal Edildi` → `rows` boş, `iptal == 1`.
  - `test_zorunlu_sutun_yoksa_baslik_bulunamadi`: yalnız `Hasta Adı;Tarih` → `AppointmentFileError.code == "baslik_bulunamadi"`, `adaylar` ilk satırı içerir.
  - `test_bos_ve_hatali_tarih_sayilir`: boş ad satırı → `bos_satir == 1`; `tarih = "32.13.2026"` → `hatali_tarih == 1`.
  - `test_buyuk_dosya_reddedilir`: 5 MB + 1 bayt → `dosya_buyuk`; 5001 veri satırı → `dosya_buyuk`.
  - `test_bilinmeyen_uzanti`: `randevu.pdf` → `dosya_gecersiz`.
  - `test_sablon_kendi_okuyucusundan_gecer`: `parse_appointment_file(template_csv(), "s.csv")` ve `template_xlsx()` → 3 satır.
- [ ] **Step 2:** `uv run pytest tests/test_appointment_file.py -q` → FAIL.
- [ ] **Step 3:** `appointment_file.py`'yi uygula.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `feat: esnek randevu dosyası okuyucusu ve şablon`

### Task 4: Atama modülü: randevu kaydı, eşleştirme, atama, görünürlük

**Files:**
- Create: `trsm/mobile_api/assignment.py`
- Test: `tests/test_assignment.py` (yeni)

**Interfaces:**
- Consumes: `AppointmentRow`, `ParseResult`, `fold_doctor_name` (Task 3); `_fold_name` (`patients.py`); `log_action` (Task 2); `patients.MOBIL_ONEK`; `queries.parse_birth_date`.
- Produces (hiçbiri commit etmez, çağıran commit eder):
  - `store_appointments(conn, parsed: ParseResult, uploader_id: int, today: date) -> dict`: Önce `tarih < today - 2 gün` olan randevu satırlarını siler. Doktor adını `fold_doctor_name(kullanici.randevu_adi)` ile `rol='doktor'` kullanıcılara eşler. Tarihi `None` olan satıra `today` yazılır. Aynı güne ait `hasta_id IS NULL` satırları silinir, sonra yenileri yazılır. Ardından `retry_unassigned(conn, uploader_id, today)` çalışır. Döner: `{"eklenen", "taninmayan_doktor", "bos_satir", "hatali_tarih", "iptal", "eslesen_hasta", "bulunan_sutunlar"}`. `log_action(..., "randevu_yukledi", ayrinti=<sayılar>)`.
  - `current_doctor(conn, hasta_id) -> int | None`.
  - `patient_match_name(conn, hasta_id) -> tuple[str, date | None] | None`: `(katlanmış ad, doğum tarihi)`. Ad `ad_soyad`'dan, o boşsa `MOBIL_ONEK` ile başlamayan `dosya_adi`'ndan alınır.
  - `find_appointment(conn, hasta_id, today) -> tuple[int, int] | None`: `(randevu_id, doktor_id)`. Kural (spec §4.4): `tarih ∈ {today, today-1}`, katlanmış ad eşit, randevuda doğum tarihi varsa hastanınkiyle eşit (hastanınki yoksa doğum tarihli randevu eşleşmez). **Farklı doktor sayısı tam 1 ise** eşleşme olur. En yeni randevunun id'si döner.
  - `assign(conn, hasta_id, doktor_id, sekil: str, actor_id: int | None, randevu_id: int | None = None) -> None`: Hedefin `rol='doktor'` olduğunu denetler, değilse `RecordError("doktor_gecersiz", ...)`. Hasta zaten bu doktordaysa hiçbir şey yapmaz. Değilse açık satırı kapatır, yeni satırı açar. `log_action("doktor_atandi" | "doktor_degistirdi")`: şekil `degistirildi`/`admin_atadi` ise `doktor_degistirdi`, değilse `doktor_atandi`. `ayrinti = {"sekil", "eski": eski_doktor_id, "yeni": doktor_id}`.
  - `apply_appointment(conn, hasta_id, actor: dict, today) -> int | None`: `find_appointment` eşleşirse ve doktor o anki doktordan farklıysa `assign(..., "randevu")`. Eşleşme yoksa, hastanın doktoru yoksa ve `actor["rol"] == "doktor"` ise `assign(..., "doktor_acti", actor["id"])`. Eşleşen randevu satırının `hasta_id` alanını doldurur. Hastanın o anki doktorunu döndürür.
  - `retry_unassigned(conn, actor_id, today) -> int`: `unassigned_patient_ids` içindeki her hasta için `find_appointment` dener ve eşleşenleri atar. Atanan sayısını döndürür.
  - `unassigned_patient_ids(conn, now: datetime) -> list[int]`: geçerli doktoru olmayan **ve** (`durum='bekliyor'` bekleyen raporu olan **ya da** son 48 saatte `hemsire_erisim` satırı açılmış) hastalar. Dokunulmamış arşiv hastası bu listeye girmez.
  - `own_patient_ids(conn, doktor_id) -> set[int]`.
  - `can_view_patient(conn, user: dict, hasta_id: int) -> bool`: yalnız `rol == 'doktor'` ve `current_doctor == user["id"]` ise True.
  - `doctor_name(conn, doktor_id) -> str | None` (`kullanici.ad_soyad`).

- [ ] **Step 1: Failing tests** in `tests/test_assignment.py`. Kurulum: `fresh_connection()`, `create_schema`, iki doktor (`randevu_adi`: `Uzm. Dr. Demo Bir`, `Demo İki`), bir hemşire, bir admin, sahte hastalar. Randevu satırları doğrudan `store_appointments(ParseResult(...))` ile yazılır.
  - `test_tek_eslesmede_randevu_doktoru_atanir`: hasta `Deneme Örnekoğlu` + doğum `1980-02-01`, randevu bugün Demo Bir → `apply_appointment` → `current_doctor == demo_bir`, `atama_sekli='randevu'`, randevu satırının `hasta_id` alanı dolu.
  - `test_buyuk_harfli_randevu_adi_eslesir`: randevu `İSMAİL IŞIK`, hasta `ismail ışık` → eşleşir.
  - `test_dunku_randevu_eslesir_onceki_gun_eslesmez`: `today-1` eşleşir, `today-2` eşleşmez.
  - `test_dogum_tarihi_uyusmazsa_eslesmez`: randevuda `1980-02-01`, hastada `1981-02-01` → `None`.
  - `test_iki_farkli_doktorla_ayni_ad_atanmamis_kalir`: aynı ad iki randevuda iki doktorla → `None`, hemşire açtıysa `current_doctor is None`.
  - `test_ayni_doktorla_iki_randevu_eslesir`: aynı ad iki randevuda ama aynı doktorla → eşleşir.
  - `test_doktor_acarsa_randevusuz_hasta_kendisine`: `actor` doktor ve randevu yok → `doktor_acti`.
  - `test_baska_doktordan_randevuda_devir`: hasta Demo Bir'de, bugün Demo İki randevusu → `apply_appointment` → Demo İki; Demo Bir'in satırının `bitis` değeri dolu; `islem_kaydi` tablosunda `doktor_atandi` satırı ve `ayrinti.eski == demo_bir`.
  - `test_liste_sonradan_yuklenince_bekleyen_hasta_atanir`: hemşire erişimi olan atanmamış hasta, sonra `store_appointments` → `eslesen_hasta == 1`, doktor atanmış.
  - `test_dokunulmamis_arsiv_hastasi_atanmaz`: aynı adlı arşiv hastası (`dosya_adi` = ad, `ad_soyad` NULL, erişimi ya da bekleyen raporu yok) → yükleme sonrası doktorsuz kalır.
  - `test_taninmayan_doktor_sayilir`: `Dr. Yok Böyle` → `taninmayan_doktor == 1`, satır yazılmaz.
  - `test_iki_gunluk_temizlik`: `today-3` tarihli satır, yeni yükleme sonrası silinmiş.
  - `test_ayni_gun_yeniden_yukleme_eslesenleri_korur`: eşleşmiş satır kalır, eşleşmemiş satır yenisiyle değişir.
  - `test_hemsireye_atama_reddedilir`: `assign(..., doktor_id=hemsire)` → `RecordError.code == "doktor_gecersiz"`.
  - `test_can_view_patient`: kendi hastası True, diğer doktorun hastası False, hemşire False, eski (devredilmiş) doktor False.
- [ ] **Step 2:** `uv run pytest tests/test_assignment.py -q` → FAIL.
- [ ] **Step 3:** `assignment.py`'yi uygula.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `feat: randevuya göre hasta-doktor ataması`

### Task 5: Admin uç noktaları: randevu yükleme, şablon, atanmamışlar, doktor değiştirme, randevu adı, oturum kapatma

**Files:**
- Modify: `trsm/mobile_api/blueprint.py`, `trsm/mobile_api/users.py`
- Test: `tests/test_mobile_assignment_endpoints.py` (yeni)

**Interfaces:**
- Consumes: Task 3 ve Task 4 fonksiyonları, `bump_session`, `log_action`.
- Produces:
  - `POST /api/m/randevular` (admin, `multipart`, alan adı `dosya`): `request.max_content_length = 5 MB + 64 KB`. Çağrılar: `parse_appointment_file` → `store_appointments` → commit → 200 + sayılar. `AppointmentFileError` olursa 400 + `{"hata", "kod", "adaylar"?}`. `RequestEntityTooLarge` olursa 413 `dosya_buyuk`.
  - `GET /api/m/randevular/sablon?bicim=csv|xlsx` (admin): `Content-Disposition: attachment; filename=randevu_sablonu.<uzantı>`.
  - `GET /api/m/atanmamis` (admin): `{"hastalar": [{"id", "ad", "dogum_tarihi" (YYYY-AA-GG | null), "bekleyen_rapor": int}]}`. Bu listede ad gizlenmez: admin atamayı yapabilmek için adı görmelidir (spec §9).
  - `PUT /api/m/hastalar/<id>/doktor` (doktor ve admin), gövde `{"doktor_id": int}`: Doktor ise `can_view_patient` False olduğunda 404. Admin her hastaya yapabilir. Şekil: doktor yaptıysa `degistirildi`, admin yaptıysa `admin_atadi`. Hedef geçersizse 400 `doktor_gecersiz`. Yanıt: `{"hasta_id", "doktor_id", "doktor_adi"}`.
  - `GET /api/m/doktorlar` (doktor ve admin): `{"doktorlar": [{"id", "ad_soyad"}]}`. "Doktoru değiştir" ekranında kullanılır.
  - `PUT /api/m/kullanicilar/<id>/randevu-adi` (admin), gövde `{"randevu_adi": str | null}`: yalnız `rol='doktor'` kullanıcılar için. Değer `fold_doctor_name` sonrası boş olamaz. Başka bir doktorda aynı değer varsa 409.
  - `POST /api/m/kullanicilar/<id>/oturumu-kapat` (admin): `bump_session`, hemşireyse erişim satırları kapatılır, `log_action("oturum_kapatildi")`.
  - `_public(user)` yanıtına `randevu_adi` eklenir.

- [ ] **Step 1: Failing tests** in `tests/test_mobile_assignment_endpoints.py` (ctx: `test_mobile_endpoints.py`'deki gibi; ayrıca ikinci bir doktor `doktor2` ve `PUT /randevu-adi` ile randevu adları):
  - `test_admin_randevu_yukler_ve_sayilari_alir`: `template_csv()` yüklenir; sahte doktorun `randevu_adi` değeri `Demo Doktor` → 200, `eklenen == 3`.
  - `test_randevu_yukleme_admin_disina_403`: doktor ve hemşire → 403.
  - `test_baslik_bulunamazsa_400_ve_adaylar`.
  - `test_sablon_indirilir`: csv ve xlsx için 200; `Content-Disposition` içinde `randevu_sablonu`.
  - `test_doktor_kendi_hastasini_devreder_sonra_goremez`: devir → 200; ardından eski doktor için `GET /hastalar/<id>` 404 (Task 6'dan sonra geçer; bu testi `@pytest.mark.xfail(strict=True, reason="Task 6")` ile yaz, Task 6'da işareti kaldır).
  - `test_baska_doktorun_hastasini_devredemez_404`.
  - `test_admin_atanmamis_hastayi_atar`: listede görünür → `PUT` → listeden düşer.
  - `test_randevu_adi_yalniz_doktora_ve_tekil`: hemşireye 400; aynı ad iki doktora 409.
  - `test_admin_oturumu_kapatir`: hemşire token'ı sonrasında 401.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Uygula.
- [ ] **Step 4:** `uv run pytest -q` → PASS (xfail hariç).
- [ ] **Step 5: Commit** `feat(mobil): randevu yükleme, atanmamış hastalar ve doktor devri uç noktaları`

### Task 6: Doktor görünürlüğü (mobil API ve demo sayfası)

**Files:**
- Modify: `trsm/mobile_api/blueprint.py`, `trsm/mobile_api/queries.py` (`list_patients`), `trsm/mobile_api/network_guard.py`, `demo_server.py`
- Modify (test kurulumu): `tests/mobile_fixtures.py`, `tests/test_mobile_endpoints.py`, `tests/test_mobile_network_guard.py`
- Test: `tests/test_mobile_visibility.py` (yeni)

**Interfaces:**
- Consumes: `can_view_patient`, `own_patient_ids` (Task 4).
- Produces:
  - `queries.list_patients(conn, today, only_ids: set[int] | None = None)`: `only_ids` verilirse yalnız bu hastalar listelenir.
  - Blueprint: `GET /hastalar` doktor için `own_patient_ids` ile süzülür. Hemşire için şimdilik boş liste döner (Task 7 dolduracak). `GET /hastalar/<id>`, `/notlar`, `/belgeler`, `GET /belgeler/<belge_id>` (belgenin `hasta_id`'si üzerinden) yalnız doktor ve `can_view_patient` için açıktır. Doktor için diğer durumlarda **404**, hemşire için **403** döner. `/ozet` yalnız doktor.
  - `tests/mobile_fixtures.assign_for_tests(conn, hasta_id, doktor_id)`: `hasta_doktor` tablosuna `doktor_acti` satırı yazar ve commit eder. Mevcut uç nokta testlerinde Ayşe ve İsmail `doktor`a atanır. Bu testlerde hemşire için beklenen 200 değerleri 403 olarak güncellenir; `GET /hastalar` hemşireye 200 + boş liste döner.
  - `network_guard.restrict_legacy_to_loopback(app, authenticate)`: `authenticate` artık `dict | None` (kullanıcı) döner. Önbellek, anahtar → `(son_geçerlilik, user_id)` tutar. Başarılı istekte `g.demo_kullanici_id = user_id` yazılır. Yerel istekte (giriş istenmiyorsa) `g.demo_kullanici_id = None` kalır.
  - `demo_server._demo_login`: yalnız `rol == 'doktor'` için kullanıcıyı döner.
  - `trsm/mobile_api/assignment.py`: `visible_person_filter(conn, user_id: int | None, env) -> set[int] | None`. `env["TRSM_KISI_ANALIZI_TUMU"] == "1"` ya da `user_id is None` (yalnız yerel geliştirme) ise `None` (süzme yok), değilse `own_patient_ids`.
  - `demo_server`: `/api/tedavi-gecis-hastalar` listeyi bu kümeyle süzer. `/api/hasta-tedavi-gecis` ve `/api/hasta-ilac-trendi` istenen kişi kümede değilse bugünkü 404 iletisini döner. Önbellekteki aday listesi değişmez, süzme yanıt anında yapılır.

- [ ] **Step 1: Failing tests** in `tests/test_mobile_visibility.py`:
  - `test_doktor_listede_yalniz_kendi_hastalarini_gorur`: Ayşe doktor1'de, İsmail doktor2'de → her biri yalnız kendi hastasını görür.
  - `test_baska_doktorun_hastasi_her_uc_noktada_404`: `@pytest.mark.parametrize` → `/hastalar/{id}`, `/hastalar/{id}/notlar`, `/hastalar/{id}/belgeler`, `/belgeler/{belge_id}` (İsmail'e sahte `belge` satırı eklenir).
  - `test_sahiplenilmemis_arsiv_hastasi_404`: `hasta_doktor` satırı olmayan hasta → doktor için 404.
  - `test_hemsire_dosya_ozet_403`: `/hastalar/{id}`, `/ozet` → 403.
  - `test_visible_person_filter`: env bayrağıyla `None`; `user_id=None` ile `None`; doktorla `{kendi hastaları}`.
  - `tests/test_mobile_network_guard.py` içine `test_demo_girisi_kullanici_idsini_g_ye_yazar` ve `test_hemsire_demo_girisi_401` (`authenticate` hemşire için `None` döner) eklenir.
  - Task 5'teki xfail işareti kaldırılır.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Uygula. Mevcut testleri `assign_for_tests` ile güncelle.
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** `feat: doktor yalnız kendi hastalarını görür; demo sayfası yalnız doktora açık`

### Task 7: Hemşire yetki penceresi

**Files:**
- Create: `trsm/mobile_api/nurse_access.py`
- Modify: `trsm/mobile_api/blueprint.py` (`POST /hastalar`, `GET /hastalar`, yeni `POST /hastalar/bul`, `/cikis` ve oturum kapatmada `close_all`), `trsm/mobile_api/patients.py`
- Test: `tests/test_nurse_access.py` (yeni)

**Interfaces:**
- Consumes: `apply_appointment`, `current_doctor`, `doctor_name` (Task 4); `log_action`; `patients._find_duplicate`, `_fold_name`, `create_patient`.
- Produces:
  - `NURSE_WINDOW = timedelta(hours=8)`.
  - `grant(conn, hemsire_id, hasta_id, neden: str, now: datetime) -> None`: Aynı hasta için açık bir satır varsa `bitis` alanını `now + 8 saat` olarak uzatır, yoksa yeni satır açar. Commit etmez.
  - `has_access(conn, hemsire_id, hasta_id, now) -> bool`.
  - `close_all(conn, hemsire_id, now) -> None`. Task 2 ve 5'teki doğrudan `UPDATE` çağrıları bununla değiştirilir.
  - `accessible_patient_ids(conn, hemsire_id, now) -> list[int]`.
  - `mask_display_name(name: str) -> str`: her kelime için ilk 2 harf + `***` (kelime ≤ 2 harfliyse ilk harf + `***`). Kelimeler tek boşlukla birleştirilir. Örnekler: `"Ahmet Yılmaz" → "Ah*** Yı***"`, `"Su Ak" → "S*** A***"`.
  - `find_exact(conn, ad_soyad: str, dogum_tarihi: date) -> int | None`: katlanmış ad ve doğum tarihi tam eşleşen **tek** hasta (mobil hastalarda `ad_soyad`, arşiv hastalarında `dosya_adi`). Eşleşme 0 ya da 2+ ise `None`.
  - `class SearchLimiter(max_calls=20, window_seconds=600)` ve metodu `allow(user_id, now_monotonic) -> bool` (bellek içi).
  - `patients.create_patient(conn, body, today, actor: dict)`: imza değişir. Hasta yazıldıktan sonra `apply_appointment` çalışır. Aktör hemşireyse `grant(..., "hasta_acti")` yapılır. Ardından `log_action("hasta_acti")` ve tek commit. Yanıta `"doktor": doctor_name | None` eklenir. Aktör hemşireyse yanıttaki `ad` alanı `mask_display_name` ile gizlenir.
  - `hasta_var` (409) ve aktör hemşireyse: `grant(..., "yinelenen_hasta")` + `apply_appointment` + commit. Yanıt `{"hata", "kod", "hasta_id", "ad": <gizli>, "doktor"}` olur.
  - `POST /api/m/hastalar/bul` (yalnız hemşire), gövde `{"ad_soyad", "dogum_tarihi": "YYYY-AA-GG"}`: Önce `SearchLimiter` (aşılırsa 429 `arama_siniri`). Bulunamazsa ya da biçim hatalıysa 200 `{"bulundu": false}` döner (biçim hatası da aynı yanıtı alır). Bulunursa `grant("tam_eslesme")`, `apply_appointment` ve 200 `{"bulundu": true, "hasta": {"id", "ad": <gizli>, "cinsiyet", "yas", "doktor"}}`. Her durumda `log_action("hasta_bul", ayrinti={"bulundu": bool})` yazılır. Aranan ad **yazılmaz**.
  - `GET /hastalar` (hemşire): `accessible_patient_ids` ile süzülür, adlar gizlenir.

- [ ] **Step 1: Failing tests** in `tests/test_nurse_access.py`:
  - `test_hemsire_hasta_acinca_erisim_ve_randevu_doktoru`: randevu yüklü → `POST /hastalar` 201, `doktor == "Demo Doktor"`, `ad == "De*** Ör***"`, `GET /hastalar` içinde 1 hasta.
  - `test_randevusuz_hasta_atanmamis_doktor_null`.
  - `test_tam_eslesme_erisim_acar`: arşiv hastası (`dosya_adi` `Deneme Örnekoğlu`, `dogum_tarihi` `01.02.1980`) → `bulundu: true`.
  - `test_yarim_ad_ve_coklu_eslesme_bulunamaz`: `"Deneme"` → `false`; aynı ad ve doğum tarihli iki hasta → `false`.
  - `test_arama_siniri_429`: 21. arama → 429.
  - `test_bul_iz_kaydinda_ad_yok`: `islem_kaydi.ayrinti::text` içinde aranan ad geçmez.
  - `test_yinelenen_hasta_gizli_adla_erisim_acar`: 409, `ad` gizli, ardından `GET /hastalar` içinde görünür.
  - `test_erisim_8_saatte_biter`: `grant` ile `now - 9 saat` → `has_access` False ve `GET /hastalar` boş.
  - `test_mask_display_name`: yukarıdaki iki örnek ve `"İsmail Işık" → "İs*** Iş***"`.
  - `test_doktor_bul_kullanamaz_403`.
  - `test_doktor_hasta_acarsa_kendisine_atanir_ve_adi_acik`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Uygula. `tests/test_mobile_patients.py`'deki `create_patient` çağrılarına `actor` eklenir.
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** `feat: hemşire yetki penceresi (8 saat, tam eşleşmeyle bulma)`

### Task 8: Gelen kutusu: gönderme, onay, red

**Files:**
- Create: `trsm/mobile_api/inbox.py`
- Modify: `trsm/mobile_api/report_record.py` (`save_report`, `_write_report`), `trsm/mobile_api/blueprint.py`
- Test: `tests/test_inbox.py` (yeni), `tests/test_mobile_report_record.py` (mevcut testler; doktor kendi hastasına kaydeder)

**Interfaces:**
- Consumes: `has_access`, `mask_display_name` (Task 7); `apply_appointment`, `current_doctor`, `can_view_patient`, `doctor_name` (Task 4); `report_record._validate`, `_clean_pages`; `log_action`.
- Produces:
  - `report_record.save_report(conn, body, user_id, today, *, gonderen_kullanici_id: int | None = None, before_commit: Callable[[cursor, int], None] | None = None)`: `gonderen_kullanici_id` değeri `belge.gonderen_kullanici_id` sütununa yazılır (`_write_report` `belge_fields`). `before_commit(cur, belge_id)` yalnız yeni belge yazıldığında, commit'ten önce aynı işlemde çağrılır. Mevcut çağrılar değişmez.
  - `inbox.submit(conn, body, user: dict, today) -> tuple[dict, int]`: `(yanıt, http_durumu)`. Adımlar spec §7.2'deki gibi:
    1. `_validate`.
    2. Hemşirede `has_access` yoksa `RecordError("erisim_yok")` (blueprint 403'e çevirir). Doktorda kendi hastası değilse 404.
    3. `apply_appointment`.
    4. Doktor ise `save_report` (201 ya da tekrar için 200).
    5. Hemşire ise `_clean_pages` + `bekleyen_rapor` INSERT (`ON CONFLICT (gonderen_kullanici_id, istek_kimligi) DO NOTHING`, sonra satır okunur) + `log_action("rapor_gonderdi")` + commit. Yeni kayıtta 202, tekrarda 200 döner. Yanıt: `{"durum": "bekliyor", "bekleyen_id", "doktor": doctor_name | None}`.
    Gövdedeki tanınmayan alanlar (`doktor_id` vb.) yok sayılır.
  - `inbox.list_for_doctor(conn, doktor_id) -> list[dict]`: `{"id", "hasta_id", "hasta_adi", "form_kodu", "form_adi", "rapor_tarihi", "gonderen", "sayfa_sayisi", "gonderme_zamani"}`. Spec §7.1'deki join kullanılır, sıralama `gonderme_zamani`'na göre eskiden yeniye.
  - `inbox.get_for_doctor(conn, doktor_id, bekleyen_id) -> dict | None`: listedeki alanlar + `sayfalar`, `onerilen_form_kodu`, `durum`. Hastanın o anki doktoru değilse `None`.
  - `inbox.approve(conn, doktor: dict, bekleyen_id, body: dict, today) -> dict`: Satırı `SELECT … FOR UPDATE` ile kilitler. Doktor yetkisizse ya da satır yoksa `None` (404). `durum != 'bekliyor'` ise `RecordError("zaten_karar_verildi")` (409). Gövde alanları (`form_kodu`, `rapor_tarihi`, `sayfalar`) verilmezse bekleyen satırdaki değerler kullanılır. `kimlik_onayi: true` zorunludur. Ardından `save_report(..., istek_kimligi=f"onay-{bekleyen_id:08d}", gonderen_kullanici_id=<gönderen>, before_commit=<durum='onaylandi', belge_id, karar alanları, log_action("rapor_onayladi")>)` çalışır. Döner: `save_report` özeti.
  - `inbox.reject(conn, doktor, bekleyen_id) -> bool | None`: `durum='reddedildi'`, `sayfalar='[]'::jsonb`, karar alanları ve `log_action("rapor_reddetti")`. Yetkisizse `None`, `durum != 'bekliyor'` ise `zaten_karar_verildi`.
  - `inbox.list_sent(conn, hemsire_id, now) -> list[dict]`: son 8 saatte gönderilenler: `{"id", "hasta_adi": <gizli>, "form_kodu", "durum", "gonderme_zamani"}`. **`sayfalar` yok.**
  - Uç noktalar: `POST /api/m/raporlar` (`inbox.submit`); `GET /api/m/gelen-kutusu`, `GET /api/m/gelen-kutusu/<id>`, `POST /api/m/gelen-kutusu/<id>/onayla`, `POST /api/m/gelen-kutusu/<id>/reddet` (yalnız doktor); `GET /api/m/gonderdiklerim` (yalnız hemşire).

- [x] **Step 1: Failing tests** in `tests/test_inbox.py` (ctx: randevu yüklenmiş; hemşire hastayı açmış ve erişimi var; `sayfalar=["MEVCUT DURUM uykusuz"]`, `form_kodu="RH.FR.005"`):
  - `test_hemsire_gonderir_202_belge_yazilmaz`: 202; `SELECT count(*) FROM belge WHERE kaynak='mobil'` sonucu 0; `bekleyen_rapor` 1 satır.
  - `test_hemsire_govdedeki_doktor_id_yok_sayilir`: gövdede `doktor_id=doktor2`, `durum='onaylandi'` → rapor doktor1'in gelen kutusunda, doktor2'nin kutusu boş, `durum='bekliyor'`.
  - `test_ayni_istek_tekrari_tek_bekleyen`: ikinci istek 200, aynı `bekleyen_id`.
  - `test_erisimsiz_hasta_403`.
  - `test_atanmamis_hastanin_raporu_atama_sonrasi_kutuda`: randevusuz hasta → gelen kutusu boş → admin atar → kutuda görünür.
  - `test_devirde_rapor_yeni_doktora_gecer`.
  - `test_onay_belge_olusturur_gonderen_dolu`: onay → 201 ya da 200 + `belge_id`; `belge.gonderen_kullanici_id == hemsire`; `kaydeden_kullanici_id == doktor1`; `bekleyen.durum == 'onaylandi'`.
  - `test_onayda_doktor_duzeltmesi_kullanilir`: gövdede `form_kodu="DIGER"` → `belge.form_kodu == "DIGER"`.
  - `test_iki_kez_onay_tek_belge`: ikinci onay → 409 `zaten_karar_verildi`, `belge` sayısı 1.
  - `test_onaydan_sonra_red_409`.
  - `test_red_metni_siler`: `sayfalar == []`, `durum == 'reddedildi'`.
  - `test_baska_doktor_gelen_kutusu_404`: `GET`, `onayla` ve `reddet` → 404.
  - `test_gonderdiklerim_metin_icermez`: yanıt JSON'unda `"uykusuz"` geçmez, `hasta_adi` gizli.
  - `test_doktor_kendi_hastasina_dogrudan_kaydeder_201`.
  - `test_doktor_baska_doktorun_hastasina_gonderemez_404`.
  - `test_gonderirken_metin_temizlenir`: sayfada `TC: 12345678901` → `bekleyen_rapor.sayfalar` içinde bu numara yok.
- [x] **Step 2:** Run → FAIL.
- [x] **Step 3:** Uygula. `tests/test_mobile_report_record.py` ve `test_mobile_endpoints.py` içindeki `/raporlar` testlerinde doktorun hastası `assign_for_tests` ile atanmış olmalıdır.
- [x] **Step 4:** `uv run pytest -q` → PASS.
- [x] **Step 5: Commit** `feat: hemşire raporu doktorun gelen kutusuna düşer; onay ve red`

### Task 9: Mobil: roller, hemşire akışı, çıkış

**Files:**
- Modify: `mobile/src/lib/roleTabs.ts` (+ `__tests__/roleTabs.test.ts`), `mobile/src/api/types.ts`, `mobile/src/api/hooks.ts`, `mobile/src/auth/AuthProvider.tsx` (çıkışta `POST /api/m/cikis`; ağ hatası çıkışı engellemez), `mobile/src/features/yeni-hasta/HastaSecAdimi.tsx`, `mobile/src/features/yeni-hasta/TurAdimi.tsx`
- Create: `mobile/src/features/yeni-hasta/HastaBulFormu.tsx`, `mobile/src/features/gonderilenler/GonderilenlerEkrani.tsx`, `mobile/app/(tabs)/gonderilenler.tsx`
- Test: `mobile/src/features/yeni-hasta/__tests__/HastaBulFormu.test.tsx`, `TurAdimi.test.tsx` ve `HastaSecAdimi.test.tsx` (güncelleme)

**Interfaces:**
- Consumes: `POST /hastalar/bul`, `POST /hastalar` (yanıtta `doktor`), `POST /raporlar` (202 + `{durum:'bekliyor', bekleyen_id, doktor}`), `GET /gonderdiklerim`, `POST /cikis`.
- Produces:
  - `TabName` türüne `'gelen' | 'gonderilenler' | 'randevu'` eklenir. Sekme düzeni: `doktor: ['ozet','dosyalar','gelen','yeni','ayarlar']`, `hemsire: ['yeni','gonderilenler','ayarlar']`, `admin: ['sistem','kullanicilar','randevu','ayarlar']`. Etiketler: `gelen: 'Gelen'`, `gonderilenler: 'Gönderilenler'`, `randevu: 'Randevu'`. `canViewPatients(rol)` yalnız `doktor` için true.
  - Tipler: `BekleyenSonuc = { durum: 'bekliyor'; bekleyen_id: number; doktor: string | null }`. `RaporKayitSonucu = RaporSonucu | BekleyenSonuc`. `HastaBulSonucu = { bulundu: false } | { bulundu: true; hasta: { id; ad; cinsiyet; yas; doktor: string | null } }`.
  - `HastaSecAdimi`: rol `hemsire` ise liste yerine `HastaBulFormu` ("Ad soyad", "Doğum tarihi", "Bul") ve bugünkü "Yeni hasta kaydet" düğmesi gösterilir. Liste kaynağı `GET /hastalar` (hemşirede yalnız kendi penceresi) "Bugün açtıklarım" başlığıyla gösterilir.
  - Doktor yeni hasta açtığında yanıttaki `doktor`, oturumdaki doktorun `ad_soyad`'ından farklıysa (randevu başka bir doktordaysa) şu uyarı gösterilir ve akış durur: `"Bu hasta Dr. {doktor} randevusunda; rapor ona gidecek ve dosyayı siz göremeyeceksiniz."` (spec §4.4).
  - Metinler: Bulunamazsa `"Bu bilgilerle hasta bulunamadı. Bilgileri kontrol edin ya da yeni hasta kaydedin."`. 429 gelirse `"Çok fazla arama yaptınız. Birkaç dakika sonra tekrar deneyin."`.
  - `TurAdimi`: yanıt `durum === 'bekliyor'` ise `onSaved` yerine "Rapor Dr. {doktor}'un onayına gönderildi" (doktor null ise "Rapor gönderildi; doktor atanınca iletilecek") gösterilir. Taslak telefondan silinir. Hasta dosyası açılmaz.
  - `GonderilenlerEkrani`: `GET /gonderdiklerim` listesi. Her satırda zaman, gizli ad, tür kodu ve durum rozeti (`Bekliyor`/`Onaylandı`/`Reddedildi`) bulunur.

- [x] **Step 1: Failing tests:**
  - `roleTabs.test.ts`: yukarıdaki üç sekme dizisi; `canViewPatients('hemsire') === false`.
  - `HastaBulFormu.test.tsx`: `bulundu:false` → bulunamadı metni; `bulundu:true` → `onSelect({id, ad})` çağrılır; 429 `ApiError` → sınır metni.
  - `TurAdimi.test.tsx`: `post` → `{durum:'bekliyor', bekleyen_id:5, doktor:'Demo Doktor'}` → "Rapor Dr. Demo Doktor'un onayına gönderildi" görünür, `onOpenFile` çağrılmaz.
- [x] **Step 2:** `cd mobile && npx jest` → FAIL.
- [x] **Step 3:** Uygula.
- [x] **Step 4:** `npx jest` ve `npx tsc --noEmit` → PASS.
- [x] **Step 5: Commit** `feat(mobil): hemşire için hasta bulma, gönderilenler ve onaya gönderme`

### Task 10: Mobil: doktor gelen kutusu ve devir; admin randevu ekranları

**Files:**
- Create: `mobile/src/features/gelen-kutusu/GelenKutusuEkrani.tsx`, `mobile/src/features/gelen-kutusu/BekleyenRaporEkrani.tsx`, `mobile/app/(tabs)/gelen.tsx`, `mobile/app/bekleyen/[id].tsx`, `mobile/src/features/dosya-detay/DoktorDegistir.tsx`, `mobile/src/features/admin/RandevuEkrani.tsx`, `mobile/app/(tabs)/randevu.tsx`
- Modify: `mobile/src/features/dosya-detay/DosyaDetayEkrani.tsx` ("Doktoru değiştir" bağlantısı), `mobile/src/features/admin/KullanicilarEkrani.tsx` (doktor satırında "Randevudaki adı" alanı + kaydet; her satırda "Oturumu kapat"), `mobile/src/api/hooks.ts`, `mobile/src/api/types.ts`, `mobile/package.json` (`npx expo install expo-document-picker`)
- Test: `mobile/src/features/gelen-kutusu/__tests__/BekleyenRaporEkrani.test.tsx`, `mobile/src/features/admin/__tests__/RandevuEkrani.test.tsx`

**Interfaces:**
- Consumes: Task 5 ve Task 8 uç noktaları.
- Produces:
  - `GelenKutusuEkrani`: liste; sekme rozetinde bekleyen sayısı (`useGelenKutusu().data.length`).
  - `BekleyenRaporEkrani`: bugünkü `TurAdimi`'nin tür seçme, tarih, sayfa metni düzenleme ve kimlik onayı parçalarını yeniden kullanır. Düğmeler "Onayla ve kaydet" ve "Reddet" ("Reddet" için onay penceresi: "Rapor silinecek. Emin misiniz?"). 409 `zaten_karar_verildi` gelirse "Bu rapor için zaten karar verilmiş." yazılır ve listeye dönülür.
  - `DoktorDegistir`: `GET /doktorlar` listesinden seçim. Onay penceresinde "Devredince bu hastayı göremeyeceksiniz." yazar. Başarılı olursa "Dosyalar" ekranına dönülür.
  - `RandevuEkrani`: "Dosya seç" (`DocumentPicker.getDocumentAsync({type: ['text/csv','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','text/plain']})`) → `client.upload('/api/m/randevular', 'dosya', …)` → sonuç sayıları ve `bulunan_sutunlar`. `baslik_bulunamadi` hatasında `adaylar` gösterilir. "Şablonu indir" sunucudan dosyayı indirip paylaşım menüsünü açar (`expo-file-system` + `Sharing`, ya da `Linking` ile sunucu adresi). "Atanmamış hastalar" listesinde her satıra doktor seçici bulunur.

- [x] **Step 1: Failing tests:**
  - `BekleyenRaporEkrani.test.tsx`: onay kutusu işaretlenmeden "Onayla ve kaydet" devre dışı; onayda `post('/api/m/gelen-kutusu/5/onayla', {form_kodu, rapor_tarihi, sayfalar, kimlik_onayi:true})`; 409 → "zaten karar verilmiş" metni.
  - `RandevuEkrani.test.tsx`: yükleme yanıtı `{eklenen:3, taninmayan_doktor:1, …}` → "3 randevu eklendi" ve "1 satırda doktor tanınmadı" görünür; `baslik_bulunamadi` → aday başlıklar görünür.
- [x] **Step 2:** `npx jest` → FAIL.
- [x] **Step 3:** Uygula.
- [x] **Step 4:** `npx jest` ve `npx tsc --noEmit` → PASS.
- [x] **Step 5: Commit** `feat(mobil): gelen kutusu, doktor devri ve randevu yükleme ekranları`

### Task 11: Yerel duman testi ve belgeler

**Files:**
- Modify: `README.md` (yeni bölüm "Hasta–doktor ataması ve hemşire akışı": roller tablosu, randevu dosyası, şablon, `TRSM_KISI_ANALIZI_TUMU`), `HANDOFF.md` (24.11.2026 bölümü), `AGENTS.md` (§5: `TRSM_KISI_ANALIZI_TUMU`, demo sayfasının yalnız doktora açık olması)

- [x] **Step 1:** `uv run pytest -q` ve `cd mobile && npx jest && npx tsc --noEmit` → hepsi PASS. Sayılar not edilir.
- [ ] **Step 2:** Yerel sunucuyu yeniden başlat (`create_schema` yeni tabloları `trsm_v2`'ye ekler). Salt-okunur kontrol: `SELECT count(*) FROM hasta_doktor`, `randevu`, `bekleyen_rapor` → 0. `belge`, `ziyaret`, `ilac_kullanimi`, `semptom_kaydi`, `hasta` sayıları HANDOFF 12.11'deki değerlerle aynı (3017 / 16988 / 18140 / 52640 / 434).
- [x] **Step 3:** Uç uca duman testi **`trsm_test` içinde, yeni bir şemada** (gerçek veritabanına sahte kayıt yazılmaz): `scripts/smoke_assignment_flow.py` adında bir betik oluştur (`--database-url` zorunlu, `trsm_test` dışını reddeder). Betik iki doktor, bir hemşire ve bir admin oluşturur; şablon randevu dosyasını yükler; hemşire hasta açar, raporu gönderir; doktor1 onaylar; doktor2 görmez. Her adımın HTTP kodlarını Flask test istemcisiyle yazdırır. Beklenen dizi: `200 201 202 201 404`.
- [x] **Step 4:** Belgeleri güncelle. HANDOFF'a açık kalanları ekle: (1) gerçek randevu dosyasının başlık satırı bekleniyor; (2) kişi düzeyindeki analizlerin açılıp açılmayacağı danışmana sorulacak; (3) Oracle'a taşınmadı; (4) mobil akış gerçek telefonda denenmedi; (5) hemşire hesapları kişiye özel açılmalı (demo `hemsire` hesabı ortak).
- [x] **Step 5: Commit** `docs: hasta-doktor ataması ve hemşire akışı; duman testi betiği`
