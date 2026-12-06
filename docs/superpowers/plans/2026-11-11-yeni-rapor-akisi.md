# Yeni Rapor Akışı Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mobilden çekilen bir rapor, seçilen/oluşturulan hastaya, türüne göre (RH.FR.xxx ya da "Diğer belge") `trsm_v2`'nin tür bazlı tablolarına kaydedilsin; hasta dosyasında tür başlığıyla görünsün.

**Architecture:** Excel yükleyicisindeki türe özel yazım (`typed_loading._load_document`) Excel'den bağımsız bir modüle (`trsm/document_writer.py`) ayrılır; hem Excel kurulumu hem yeni mobil kayıt (`trsm/mobile_api/report_record.py`) onu kullanır. OCR düz metni tür kurallarının beklediği `(sol, sag)` satırlarına `trsm/ocr_rows.py` ile çevrilir. Şema değişiklikleri `trsm/schema.sql`'e eklemeli/idempotent olarak girer (her bağlantıda `create_schema` çalışıyor), böylece `trsm_v2` yeniden kurulmadan güncellenir.

**Tech Stack:** Python 3.12 + uv, Flask, psycopg 3, PostgreSQL 16; Expo/React Native + TypeScript, jest.

**Spec:** `docs/superpowers/specs/2026-11-11-yeni-rapor-akisi-design.md`

## Global Constraints

- Gerçek hasta verisi okunmaz/yazdırılmaz (CLAUDE.md). Doğrulama sahte veriyle; gerçek veritabanında yalnız sayılar ve salt-okunur sorgular.
- **Gerçek OCR testi yok.** Testler `OcrQueue(reader=...)` sahte okuyucuyla ya da doğrudan metinle.
- `trsm_v2`'deki Excel kaynaklı kayıtlar değişmez; Excel kurulumunun sayıları (`run_typed_pipeline` raporu) aynı kalır.
- Kimlik yalnız `hasta` tablosunda; metin, `ham_satir`, tür tabloları, `belge.kaynak_dosya_adi` kimlik içermez.
- Kayıt sınırları (`anonymous_record.py`'deki gibi): en fazla 20 sayfa, sayfa başına 20.000 karakter, toplam 100.000 karakter, istek 512 KB.
- Rapor tarihi `YYYY-AA-GG`, ileri tarih olamaz; varsayılan bugün. Hasta doğum tarihi DB'de `GG.AA.YYYY`. Cinsiyet `Kadın`/`Erkek`.
- Roller: yeni uç noktalar `CLINICAL_ROLES` (`doktor`, `hemsire`).
- "Diğer belge" kodu `DIGER`, adı `Diğer belge`. Eski `form_kodu IS NULL` (belirsiz) kayıtları değişmez.
- Test komutu: `uv run pytest -q` (şu an 370 geçiyor); mobil: `cd mobile && npx jest`.
- Commit sonu: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- Aynı istek kimliğiyle ikinci kayıt (çift dokunma/ağ tekrarı) → yeni belge açılmaz, ilk sonucun aynısı döner. (Task 5 testi)
- Hastanın adı metinde etiketsiz geçer ("Ayşe Örnek bugün geldi") ya da Türkçe büyük harfle ("AYŞE ÖRNEK") → maskelenir. (Task 4 testi)
- Kayıt ortasında hata (örn. ilaç çıkarımı istisna) → hiçbir tabloya yarım satır yazılmaz. (Task 5 testi)
- Var olmayan `hasta_id` ya da başka türlü geçersiz `form_kodu` → 400/404, yazım yok. (Task 6 testi)
- Mobil kayıt içeren hedefi `--overwrite` ile legacy vermeden silmek → reddedilir. (Task 7 testi)

---

### Task 1: Şema: mobil kayıt alanları

**Files:**
- Modify: `trsm/schema.sql`
- Test: `tests/test_typed_schema.py`

**Interfaces:**
- Produces (sütunlar, hepsi mevcut DB'ye `ADD COLUMN IF NOT EXISTS` ile eklenir):
  - `hasta.ad_soyad TEXT` (mobil hastanın görünen adı; arşiv hastasında NULL). Mobil hastanın `dosya_adi` değeri `mobil:<uuid4-hex>` (benzersizlik korunur, aynı adlı iki hasta olabilir).
  - `belge.kaynak TEXT NOT NULL DEFAULT 'excel' CHECK (kaynak IN ('excel','mobil'))`, `belge.kaydeden_kullanici_id INTEGER REFERENCES kullanici(id)`, `belge.kayit_zamani TEXT`, `belge.onerilen_form_kodu TEXT`, `belge.tur_belirleme TEXT CHECK (tur_belirleme IS NULL OR tur_belirleme IN ('sistem_onayli','doktor_degistirdi'))`, `belge.istek_kimligi TEXT UNIQUE`.
  - `belge_sayfa.tur_kaynagi` CHECK listesine `'mobil_doktor'` eklenir (kısıt adı `belge_sayfa_tur_kaynagi_check`; `DO $$ … $$` bloğuyla düşür-yeniden ekle, idempotent).
  - `ziyaret.belge_id INTEGER REFERENCES belge(id)` (NULL olabilir) + `idx_ziyaret_belge`.
  - `form_turu` satırı `('DIGER', 'Diğer belge')` (`ON CONFLICT DO NOTHING`).

- [ ] **Step 1: Failing tests** in `tests/test_typed_schema.py`:
  - `test_mobil_sutunlari_var`: `create_schema` sonrası `table_columns(conn, "belge") ⊇ {"kaynak","kaydeden_kullanici_id","kayit_zamani","onerilen_form_kodu","tur_belirleme","istek_kimligi"}`, `"ad_soyad" in table_columns(conn,"hasta")`, `"belge_id" in table_columns(conn,"ziyaret")`.
  - `test_diger_form_turu_ve_mobil_tur_kaynagi`: `SELECT ad FROM form_turu WHERE kod='DIGER'` → `'Diğer belge'`; `belge_sayfa`'ya `tur_kaynagi='mobil_doktor'` ile INSERT başarılı, `'uydurma'` ile `CheckViolation`.
  - `test_sema_iki_kez_uygulanabilir`: `create_schema(conn)` iki kez → hata yok; eski şemayla (yeni sütunlar olmadan) oluşturulmuş bir `belge` satırı sonradan `kaynak='excel'` okunur.
- [ ] **Step 2:** `uv run pytest tests/test_typed_schema.py -q` → yeni testler FAIL.
- [ ] **Step 3:** `trsm/schema.sql`'e eklemeler (tablo tanımlarının sonrasına, `ALTER TABLE … ADD COLUMN IF NOT EXISTS` biçiminde).
- [ ] **Step 4:** `uv run pytest -q` → hepsi PASS.
- [ ] **Step 5: Commit** `feat: mobil rapor kaydı için şema alanları`

### Task 2: Türe özel yazımı Excel'den ayır

**Files:**
- Create: `trsm/document_writer.py`
- Modify: `trsm/typed_loading.py:207-351` (`_load_document`, `_load_clinical_notes`)
- Test: `tests/test_document_writer.py`, mevcut `tests/test_typed_loading.py`

**Interfaces:**
- Produces:
  - `write_document(cur, report: defaultdict[int], *, hasta_id: int, form_code: str | None, source_name: str, pages: list[tuple[int, str, list[dict]]], question_ids: dict[str, int], belge_fields: dict | None = None, demographics: dict | None = None) -> int` — `belge`, `belge_sayfa`, `ham_satir` ve tür tablolarını yazar, `belge_id` döner. `pages` = `[(sayfa_no, tur_kaynagi, rows)]`; her `row` = `{"sol","sag","sol_mask","sag_mask","tarih"}` (bugünkü Excel satır sözlüğü). `belge_fields` `belge`'nin ek sütunlarını (Task 1) taşır. `demographics` None ise 002'den demografi toplanmaz (mobil).
  - `ziyaret` satırlarına `belge_id` yazılır (Excel dahil; sayılar değişmez).
  - `CLINICAL_FORMS`, `_mask`, `_relationship_only`, `_section_date` bu modüle taşınır; `typed_loading` buradan alır.
- Consumes: `trsm.form_parsing` ayrıştırıcıları, Task 1 sütunları.

- [ ] **Step 1: Failing test** `tests/test_document_writer.py::test_write_document_risk_ve_ham_satir`: boş şemada bir hasta, `form_code="RH.FR.004"`, tek sayfa, satırlar `[("İntihar düşüncesi var mı","HAYIR"),("Silahlara erişimi var mı","EVET")]` → `belge.form_kodu='RH.FR.004'`, `belge_sayfa` 1, `ham_satir` 2, `risk_cevabi` 2 satır, `report["risk_cevabi"] == 2`.
- [ ] **Step 2: Failing test** `test_write_document_005_ziyaret_belgeye_bagli`: 005, iki satır → `ziyaret` 2, hepsinde `belge_id` = dönen id, `hasta_takip_notu` 2.
- [ ] **Step 3:** Run → FAIL (modül yok).
- [ ] **Step 4:** Implement: `_load_document`'ın gövdesini taşı; `typed_loading._load_document` artık satırları hazırlayıp `write_document` çağırır (tarih ileri doldurma ve `dolu_tarih` Excel tarafında kalır, `write_document` `row["dolu_tarih"]`'i yoksa `row["tarih"]`'i kullanır).
- [ ] **Step 5:** `uv run pytest -q` → hepsi PASS (özellikle `test_typed_loading.py`, `test_typed_pipeline.py` değişmeden).
- [ ] **Step 6: Commit** `refactor: türe özel belge yazımı document_writer'a ayrıldı`

### Task 3: OCR metninden satırlar ve tür önerisi

**Files:**
- Create: `trsm/ocr_rows.py`
- Test: `tests/test_ocr_rows.py`

**Interfaces:**
- Produces:
  - `page_rows(text: str, form_code: str | None, report_date: str) -> list[dict]` — `write_document`'ın beklediği satır sözlükleri (`sol`, `sag`, `tarih`; `*_mask` alanları Task 5'te doldurulur). Kurallar (spec §12.4):
    - Boş satırlar atlanır.
    - Satır `EVET`/`HAYIR` (büyük/küçük harf, Türkçe), `☑`/`☐`/`✓` işaretli seçenekle bitiyorsa son simge/kelime `sag`, kalanı `sol`.
    - `form_code` ∈ `CLINICAL_FORMS` ise: satır başında tarih (`GG.AA.YYYY`, `GG/AA/YY` …) yeni bir ziyaret başlatır; sonraki tarihe kadarki satırlar `sol`'da `"\n"` ile birleşir; tarih yoksa sayfanın tamamı tek satır. `tarih` = satırdaki tarih (ISO `YYYY-AA-GG`'ye çevrilmiş), yoksa `report_date`.
    - Diğer türlerde her satır bir `row`, `tarih` = satırdaki tarih ya da None.
  - `suggest_form_code(pages: list[str]) -> dict` → `{"form_kodu": str, "kaynak": "ocr_kod" | "govde_kelime" | "bulunamadi"}`. Sıra: ilk sayfada `page_types._CODE_PATTERN` → sonra herhangi sayfada kod → `_page_body_code` (satırlar `page_rows(..., None, ...)` ile) → `{"form_kodu":"DIGER","kaynak":"bulunamadi"}`. Kod `VALID_CODES` dışındaysa yok sayılır.

- [ ] **Step 1: Failing tests:**
  - `test_evet_hayir_sag_hucreye`: `"İntihar düşüncesi var mı HAYIR"` → `sol="İntihar düşüncesi var mı"`, `sag="HAYIR"`.
  - `test_005_tarihle_ziyaret_bolunur`: `"12.03.2024 Sertralin 50 mg\nuyku iyi\n15.04.2024 doz 100 mg"`, `"RH.FR.005"`, `"2026-11-11"` → 2 satır; ilki `tarih="2024-03-12"`, `sol` iki satırı içerir; ikincisi `"2024-04-15"`.
  - `test_005_tarihsiz_sayfa_tek_ziyaret_rapor_tarihi`: 3 satırlık tarihsiz metin → 1 satır, `tarih="2026-11-11"`.
  - `test_tur_onerisi_koddan`: `["RH.FR.001 BAKIM PLANI …"]` → `{"form_kodu":"RH.FR.001","kaynak":"ocr_kod"}`; bozuk yazım `"R H.FR-004"` → `RH.FR.004`.
  - `test_tur_onerisi_govdeden_ve_bulunamadi`: üç risk sorusu+cevap metni → `RH.FR.004`/`govde_kelime`; `"Epikriz …"` → `DIGER`/`bulunamadi`; `"RH.FR.007"` (geçersiz) → `bulunamadi`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `feat: OCR metnini satırlara çevirme ve tür önerisi`

### Task 4: Hasta oluşturma ve hastanın kendi adını maskeleme

**Files:**
- Create: `trsm/mobile_api/patients.py`
- Modify: `trsm/deidentification.py`
- Test: `tests/test_mobile_patients.py`, `tests/test_deidentification.py`

**Interfaces:**
- Produces:
  - `mask_names(text: str, names: list[str]) -> tuple[str, int]` (`deidentification.py`): her adın ad ve soyad parçalarını (2+ harfli, Türkçe büyük/küçük harf duyarsız, kelime sınırlı) `[İSİM]` ile değiştirir; kaç değişiklik yapıldığını döner.
  - `create_patient(conn, body: dict, today: date) -> dict` → `{"id", "ad", "cinsiyet", "yas", "yinelenen": False}`. `body` = `{"ad_soyad", "dogum_tarihi" (YYYY-AA-GG), "cinsiyet" ("Kadın"|"Erkek"), "yine_de_ekle": bool}`. Ad en az iki kelime (mobil `validateKimlik` ile aynı kural); doğum tarihi geçerli ve ileri değil. Aynı `ad_soyad` (Türkçe katlamalı karşılaştırma, `queries.turkish_fold`) + aynı doğum tarihiyle ya da arşivde aynı `dosya_adi` ile hasta varsa ve `yine_de_ekle` değilse `RecordError("hasta_var", …)` ve mevcut hastanın id'si (`exc.hasta_id`).
  - `patient_names(conn, hasta_id: int) -> list[str]` → `[ad_soyad, dosya_adi]` içinden `mobil:` ile başlamayan, boş olmayanlar.
  - `RecordError` `anonymous_record.py`'den buraya (ya da ortak `trsm/mobile_api/errors.py`'ye) taşınır; `hasta_id` isteğe bağlı alanı olur.
- Consumes: Task 1 (`hasta.ad_soyad`).

- [ ] **Step 1: Failing tests:**
  - `test_mask_names_etiketsiz_ve_buyuk_harf`: `mask_names("Ayşe Örnek bugün geldi. AYŞE ÖRNEK sakin.", ["Ayşe Örnek"])` → metinde "Ayşe", "Örnek", "AYŞE", "ÖRNEK" yok, sayı 4; `"Ayşegül"` değişmez.
  - `test_hasta_olustur`: geçerli body → `hasta` satırı `ad_soyad='Ayşe Örnek'`, `dosya_adi` `mobil:` ile başlıyor, `dogum_tarihi='05.03.1984'`, `cinsiyet='Kadın'`, kaynak sütunları `'mobil'`.
  - `test_ayni_ad_ve_dogum_uyarir`: ikinci kez → `RecordError` kodu `hasta_var`, `hasta_id` ilkinin id'si; `yine_de_ekle=True` ile ikinci hasta açılır.
  - `test_gecersiz_hasta_bilgisi`: tek kelime ad, ileri doğum tarihi, cinsiyet `"X"` → sırayla `ad_gecersiz`, `dogum_tarihi_gecersiz`, `cinsiyet_gecersiz`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** `feat: mobil hasta kaydı ve hastanın kendi adının maskelenmesi`

### Task 5: Raporu kaydet (tek işlem, tekrar korumalı)

**Files:**
- Create: `trsm/mobile_api/report_record.py`
- Modify: `trsm/mobile_api/anonymous_record.py` (ilaç/semptom çıkarımını paylaşılan fonksiyona ayır)
- Test: `tests/test_mobile_report_record.py`

**Interfaces:**
- Produces:
  - `extract_clinical(cur, ziyaret_rows: list[tuple[int, str]], surface_forms) -> tuple[list[str], int]` — her `(ziyaret_id, metin)` için `ilac_kullanimi` ve `semptom_kaydi` yazar (bugünkü `save_anonymous_record` döngüsünün aynısı); ilaç adları ve semptom sayısını döner.
  - `save_report(conn, body: dict, user_id: int, today: date) -> dict`. `body` = `{"istek_kimligi": str (8–64, [A-Za-z0-9-]), "hasta_id": int, "form_kodu": str (VALID_CODES ∪ {"DIGER"}), "onerilen_form_kodu": str | None, "rapor_tarihi": "YYYY-AA-GG" | None, "sayfalar": list[str], "kimlik_onayi": true}`. Dönüş: `{"belge_id", "form_kodu", "form_adi", "tablolar": {tablo: satır_sayısı}, "ilaclar": [...], "semptom_sayisi", "kayit_oncesi_temizlenen": {tür: sayı}, "tekrar": bool}`.
  - Akış: doğrula → aynı `istek_kimligi` varsa o belgenin özetini `tekrar: True` ile döndür → her sayfaya `deidentify` + `mask_names(patient_names(...))` → `_write_report(...)` → tek `commit`.
  - `_write_report(cur, *, hasta_id: int, form_kodu: str, onerilen_form_kodu: str | None, rapor_tarihi: str, sayfalar: list[str], kaydeden_kullanici_id: int | None, istek_kimligi: str, kayit_zamani: str, surface_forms) -> dict` — temizlenmiş sayfa metinlerinden `page_rows` → `write_document` (`form_kodu='DIGER'` olarak yazılır; `write_document` `DIGER` için tür tablosu ve `ziyaret` yazmaz) → bu belgenin `ziyaret` satırlarından `extract_clinical`; özet sözlüğünü döner, commit etmez. Task 7 bunu yeniden kurulumda kullanır. `belge_fields` = `kaynak='mobil'`, `kaydeden_kullanici_id`, `kayit_zamani` (ISO, saniye), `onerilen_form_kodu`, `tur_belirleme` (`'sistem_onayli'` eşitse, değilse `'doktor_degistirdi'`), `istek_kimligi`; `kaynak_dosya_adi = "mobil:" + istek_kimligi`; `belge.tarih` = rapor tarihi; sayfaların `tur_kaynagi='mobil_doktor'`.
  - Hata → `conn.rollback()`, istisna yükselir.
- Consumes: Task 2 `write_document`, Task 3 `page_rows`, Task 4 `mask_names`/`patient_names`/`RecordError`.

- [ ] **Step 1: Failing tests:**
  - `test_001_rapor_tablolara_yazilir`: sahte hasta + `"RH.FR.001"`, iki sayfa (`"MEVCUT DURUM uykusuz\nAMAÇ/HEDEF uyku düzeni"`…) → `belge` 1 (`kaynak='mobil'`, `form_kodu='RH.FR.001'`, `ilk_sayfa=1`, `son_sayfa=2`), `belge_sayfa` 2, `ham_satir` ≥ 2, `bakim_plani_satiri` ≥ 1, `ziyaret` ≥ 1 hepsi `belge_id`'li.
  - `test_005_ilac_ve_semptom`: `"RH.FR.005"`, `"12.03.2024 Lustral 50 mg başlandı, uykusuzluk"` → `ilac_kullanimi` ≥ 1, `ziyaret.tarih='2024-03-12'`.
  - `test_diger_belge_yalniz_metin`: `"DIGER"` → `belge.form_kodu='DIGER'`, `ham_satir` dolu, tür tablolarında ve `ziyaret`'te bu belgeye ait satır yok.
  - `test_doktor_turu_degistirdi`: `onerilen_form_kodu="RH.FR.005"`, `form_kodu="RH.FR.004"` → `tur_belirleme='doktor_degistirdi'`, `onerilen_form_kodu='RH.FR.005'`; eşitse `'sistem_onayli'`.
  - `test_kimlik_sizmaz`: hasta "Ayşe Örnek"; metin `"Ayşe Örnek TC 10000000146 Tel 0532 111 22 33 HAYIR"` → `hasta` dışındaki bütün metin sütunlarında (`ham_satir.sol_metin/sag_metin`, `ziyaret.ham_mudahale_metni`, `hasta_takip_notu`, `bakim_plani_satiri.*`, `belge.kaynak_dosya_adi`) "Ayşe", "Örnek", "10000000146", "0532" geçmez.
  - `test_ayni_istek_tek_belge`: aynı body iki kez → `SELECT COUNT(*) FROM belge WHERE kaynak='mobil'` = 1, ikinci dönüşte `tekrar is True`, `belge_id` aynı.
  - `test_hata_olursa_hicbir_sey_yazilmaz`: `extract_clinical`'ı istisna atacak şekilde monkeypatch → `belge`, `ziyaret`, `ham_satir` sayıları önceki gibi.
  - `test_gecersiz_girdi`: onay yok → `onay_gerekli`; bilinmeyen `form_kodu` → `tur_gecersiz`; olmayan `hasta_id` → `hasta_yok`; 21 sayfa → `sayfa_gecersiz`; ileri tarih → `tarih_gecersiz`; kötü `istek_kimligi` → `istek_gecersiz`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement; `save_anonymous_record` `extract_clinical`'ı kullanacak şekilde sadeleşir (davranışı aynı; `tests/test_mobile_anonymous_record.py` geçmeye devam eder — kaldırılması Task 6'da).
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** `feat: mobil raporu türüne göre tek işlemde kaydetme`

### Task 6: Mobil API uç noktaları

**Files:**
- Modify: `trsm/mobile_api/blueprint.py`, `trsm/mobile_api/queries.py`
- Delete: `trsm/mobile_api/anonymous_record.py` kalan kısmı ve `tests/test_mobile_anonymous_record.py` (paylaşılan `extract_clinical` `report_record.py`'ye taşınır)
- Test: `tests/test_mobile_endpoints.py`

**Interfaces:**
- Produces (hepsi `@requires(*CLINICAL_ROLES)`, hata biçimi `_error(status, code, message)`):
  - `POST /api/m/hastalar` → 201 `create_patient` sonucu; `hasta_var` → 409 `{"hata":{"kod":"hasta_var",…},"hasta_id":…}`; diğer `RecordError` → 400.
  - `POST /api/m/rapor/tur-onerisi` body `{"sayfalar":[str]}` → 200 `suggest_form_code` sonucu + `"form_adi"` (`form_turu.ad`). DB'ye yazmaz.
  - `POST /api/m/raporlar` → 201 `save_report(conn, body, g.mobil_kullanici["id"], today())`; `tekrar` ise 200. `max_content_length = 512*1024`.
  - `GET /api/m/hastalar/<id>/belgeler` → `{"belgeler":[{"id","form_kodu","form_adi","tarih","sayfa_sayisi","kaynak"}]}` (tarih azalan, sonra id azalan; `form_kodu` NULL ise `form_adi="Türü belirsiz"`). Yeni fonksiyon `queries.patient_documents(conn, hasta_id)`.
  - `GET /api/m/belgeler/<id>` → `{"id","hasta_id","form_kodu","form_adi","tarih","kaynak","sayfalar":[{"sayfa_no","metin"}]}`; `metin` = o sayfanın `ham_satir`'ları sırayla, her satır `sol_metin` + (varsa) `" " + sag_metin`, `"\n"` ile. Yeni `queries.document_detail(conn, belge_id)`.
  - `queries.list_patients` ve `patient_detail`: `"ad"` = `COALESCE(ad_soyad, dosya_adi)`.
  - `POST /api/m/kayit/anonim` **kaldırılır** (404).
- Consumes: Task 3, 4, 5.

- [ ] **Step 1: Failing tests** (`tests/test_mobile_endpoints.py`, mevcut fixture'larla doktor token'ı):
  - `test_hasta_olustur_ve_listede_adiyla`: POST 201; `GET /hastalar` içinde `ad == "Ayşe Örnek"`; aynı body tekrar → 409, `hasta_id` aynı.
  - `test_tur_onerisi_ucu`: `{"sayfalar":["RH.FR.006 EV ZİYARETİ"]}` → `form_kodu="RH.FR.006"`, `form_adi="Ev Ziyareti"`; DB'de `belge` sayısı değişmez.
  - `test_rapor_kaydet_ve_belgelerde_gor`: hasta oluştur → `POST /raporlar` (001) 201 → `GET /hastalar/<id>/belgeler` ilk öğe `form_kodu="RH.FR.001"`, `form_adi="Bakım Planı – Değerlendirme"`, `kaynak="mobil"` → `GET /belgeler/<id>` `sayfalar` uzunluğu 2.
  - `test_rapor_kaydet_tekrar_200`: aynı body ikinci kez 200, `tekrar` true.
  - `test_rapor_gecersiz_400_404`: olmayan hasta → 400 `hasta_yok`; `form_kodu="X"` → 400 `tur_gecersiz`; olmayan belge `GET /belgeler/999999` → 404.
  - `test_anonim_uc_kaldirildi`: `POST /kayit/anonim` → 404.
  - `test_admin_rapor_kaydedemez`: admin token ile `POST /raporlar` → 403.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** `feat: hasta, tür önerisi, rapor kaydı ve belge uç noktaları; anonim uç kaldırıldı`

### Task 7: Yeniden kurulumda mobil kayıtları koru

**Files:**
- Modify: `trsm/legacy_copy.py`, `trsm/typed_pipeline.py`
- Test: `tests/test_legacy_copy.py`, `tests/test_typed_pipeline.py`

**Interfaces:**
- Produces:
  - `copy_mobile_reports(src_conn, dst_conn, today) -> dict` (`legacy_copy.py`) → `{"mobil_hasta": n, "mobil_belge": n}`. Kaynakta `belge` tablosu ya da `kaynak` sütunu yoksa (eski `trsm`) hiçbir şey yapmaz. Her `kaynak='mobil'` belge için: hasta `dosya_adi` `mobil:` ile başlıyorsa hasta satırı (aynı `dosya_adi` yoksa) kopyalanır; değilse hedefte aynı `dosya_adi`'lı arşiv hastası bulunur (yoksa belge atlanır, rapora `mobil_belge_hastasiz` sayılır). Belge, `ham_satir` metinlerinden sayfa metinleri yeniden kurularak `save_report`'un iç yazım yoluyla (aynı `istek_kimligi`, `form_kodu`, `onerilen_form_kodu`, `tarih`, `kaydeden_kullanici_id` kullanıcı adıyla eşlenerek) **yeniden üretilir** — tür tabloları güncel ayrıştırıcılarla oluşur.
  - `run_typed_pipeline`: `copy_non_excel_data`'dan sonra `copy_mobile_reports` çağrılır, sayılar rapora eklenir. `overwrite` + legacy yok + hedefte `belge.kaynak='mobil'` varsa `ValueError` (mesajda hasta adı yok).
  - README "Tür bazlı şema" bölümüne: yeniden kurulum, **çalışan veritabanının üzerine değil yeni bir veritabanına** (`trsm_v3` gibi) `--legacy-database-url <şu anki DATABASE_URL>` ile yapılır, sonra `.env` çevrilir; aksi halde mobil kayıtlar kaybolur.
- Consumes: Task 5 `_write_report` (metin zaten temizlenmiş olduğundan yeniden `deidentify` gerekmez; `kayit_zamani` kaynaktan korunur).

- [ ] **Step 1: Failing tests:**
  - `test_mobil_rapor_yeni_veritabanina_tasinir`: kaynak şemada mobil hasta + 001 raporu (Task 5 ile) → boş hedef şemaya `copy_mobile_reports` → hedefte `belge.kaynak='mobil'` 1, aynı `istek_kimligi`, `bakim_plani_satiri` ≥ 1, `hasta.ad_soyad='Ayşe Örnek'`.
  - `test_arsiv_hastasina_bagli_rapor_eslesir_ya_da_sayilir`: arşiv `dosya_adi='Klasor A'` hastasına rapor → hedefte aynı `dosya_adi` varsa bağlanır; yoksa `mobil_belge_hastasiz == 1`.
  - `test_eski_trsm_kaynaginda_bos_gecer`: `belge` tablosu olmayan kaynak → `{"mobil_hasta":0,"mobil_belge":0}`.
  - `test_legacy_yoksa_mobil_kayitli_hedef_silinmez` (`test_typed_pipeline.py`): hedefte mobil belge var, `overwrite=True`, legacy yok → `ValueError`, hedef satır sayıları aynı.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement + README.
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** `feat: yeniden kurulumda mobil raporlar korunur`

### Task 8: Mobil: hasta seç/oluştur, çok sayfa, tür ve kaydet

**Files:**
- Modify: `mobile/src/features/yeni-hasta/YeniHastaEkrani.tsx`, `KimlikAdimi.tsx`, `RaporAdimi.tsx`, `mobile/src/api/types.ts`, `mobile/src/api/hooks.ts`
- Create: `mobile/src/features/yeni-hasta/HastaSecAdimi.tsx`, `mobile/src/features/yeni-hasta/TurAdimi.tsx`, `mobile/src/features/yeni-hasta/rapor.ts`
- Test: `mobile/src/features/yeni-hasta/__tests__/rapor.test.ts`, `__tests__/TurAdimi.test.tsx`, mevcut `RaporAdimi.test.tsx`

**Interfaces:**
- Produces:
  - `types.ts`: `TurOnerisi = { form_kodu: string; form_adi: string; kaynak: 'ocr_kod'|'govde_kelime'|'bulunamadi' }`, `RaporSonucu` (Task 6 `POST /raporlar` dönüşü), `BelgeOzeti`, `BelgeDetayi` (Task 6 alanları birebir).
  - `rapor.ts`: `FORM_TURLERI: {kod: string; ad: string}[]` (RH.FR.001…010 ve F-TRSM-07, sonda `{kod:'DIGER', ad:'Diğer belge'}`; adlar `schema.sql`'deki `form_turu` ile aynı), `newRequestId(): string` (UUID v4 benzeri, `[A-Za-z0-9-]`), `buildReportBody(args: {hastaId: number; formKodu: string; onerilen: string | null; raporTarihi: string; sayfalar: string[]; istekKimligi: string}): object` (`kimlik_onayi: true` dahil).
  - Akış (`YeniHastaEkrani`): `adim: 'hasta' | 'sayfalar' | 'tur' | 'bitti'`.
    - `HastaSecAdimi`: `useHastalar()` listesi + ad araması (istemcide, `turkish_fold` eşdeğeri `@/lib` içinde varsa onu kullan) + "Yeni hasta kaydet" (mevcut `KimlikAdimi` alanları: ad-soyad, doğum tarihi, cinsiyet; TC alanı kaldırılır) → `POST /api/m/hastalar`; 409'da "Bu hasta zaten kayıtlı" + "Onu seç" / "Yine de yeni ekle".
    - `RaporAdimi`: bugünkü çok sayfa + karartma + sayfa başına OCR aynen; bitince `POST /rapor/tur-onerisi`.
    - `TurAdimi`: rozet `"{form_kodu} — {form_adi}"` ("Diğer belge"de yalnız ad), kaynak açıklaması (`ocr_kod`: "başlıktan bulundu", `govde_kelime`: "içerikten tahmin edildi", `bulunamadi`: "tür bulunamadı"), "Türü değiştir" seçici (`FORM_TURLERI`), sayfa sayfa düzenlenebilir metin, rapor tarihi (`DateField`, varsayılan bugün), kimlik onayı kutusu, Kaydet → `POST /raporlar` (aynı `istekKimligi` yeniden denemelerde korunur).
    - `bitti`: "Rapor kaydedildi: {form_adi}" + hangi tabloya kaç satır yazıldı + "Hastanın dosyasını aç".
  - Taslak (`taslak.ts`) ve cihazda kalan kimlik alanları davranışı korunur; `AnonymousResult` ve `/kayit/anonim` çağrısı kaldırılır.
- Consumes: Task 6 uç noktaları.

- [ ] **Step 1: Failing tests:**
  - `rapor.test.ts`: `FORM_TURLERI` 12 öğe, sonuncusu `DIGER`; `newRequestId()` iki çağrıda farklı ve `/^[A-Za-z0-9-]{8,64}$/`; `buildReportBody` alan adları Task 6 ile birebir.
  - `TurAdimi.test.tsx`: öneri `{form_kodu:'RH.FR.001', form_adi:'Bakım Planı – Değerlendirme', kaynak:'ocr_kod'}` ile render → metin "RH.FR.001 — Bakım Planı – Değerlendirme" ve "başlıktan bulundu" görünür; türü `RH.FR.004` seçince rozet değişir; onay kutusu işaretsizken Kaydet devre dışı; Kaydet → `client.post('/api/m/raporlar', objectContaining({form_kodu:'RH.FR.004', onerilen_form_kodu:'RH.FR.001'}))`.
- [ ] **Step 2:** `cd mobile && npx jest` → yeni testler FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `cd mobile && npx jest && npx tsc --noEmit` → PASS.
- [ ] **Step 5: Commit** `feat(mobil): hasta seç/oluştur, tür onayı ve tür bazlı rapor kaydı`

### Task 9: Mobil: hasta dosyasında raporlar

**Files:**
- Modify: `mobile/src/features/dosya-detay/DosyaDetayEkrani.tsx`, `mobile/src/api/hooks.ts`
- Create: `mobile/app/belge/[id].tsx`, `mobile/src/features/dosya-detay/BelgeEkrani.tsx`
- Test: `mobile/src/features/dosya-detay/__tests__/BelgeEkrani.test.tsx`

**Interfaces:**
- Produces: `useBelgeler(hastaId)`, `useBelge(id)` (`hooks.ts`, mevcut `useNotlar` kalıbıyla); dosya ekranında "Raporlar" bölümü: her satır `"{form_kodu} — {form_adi}"`, tarih, sayfa sayısı, "arşiv"/"mobil" etiketi; dokununca `/belge/[id]`; `BelgeEkrani` başlıkta rozet, altında sayfa sayfa metin.
- Consumes: Task 6 `GET /hastalar/<id>/belgeler`, `GET /belgeler/<id>`.

- [ ] **Step 1: Failing test** `BelgeEkrani.test.tsx`: sahte `BelgeDetayi` (`form_kodu:'RH.FR.005'`, 2 sayfa) → "RH.FR.005 — Hasta Takip Formu", "Sayfa 1", "Sayfa 2" ve sayfa metinleri görünür; `form_kodu:null` → "Türü belirsiz".
- [ ] **Step 2:** `npx jest` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `npx jest && npx tsc --noEmit` → PASS.
- [ ] **Step 5: Commit** `feat(mobil): hasta dosyasında tür başlıklı raporlar`

### Task 10: Yerel `trsm_v2`'de duman testi ve belgeler

**Files:**
- Modify: `HANDOFF.md` (git dışı), `README.md` (Mobil bölümü)

- [ ] **Step 1:** Yerel sunucuyu yeniden başlat (`TRSM_HOST=0.0.0.0`, port 8765; çalışan süreci kapatıp aynı ayarla) → `create_schema` yeni sütunları `trsm_v2`'ye ekler. Doğrula (yalnız sayılar): `SELECT kaynak, COUNT(*) FROM belge GROUP BY 1` → yalnız `excel | 3017`; `scripts/compare_databases.py --old <yedek trsm> --new <trsm_v2>` sayıları 11.11.2026 kurulumuyla aynı (ziyaret 16988, ilac_kullanimi 18140, semptom_kaydi 52640).
- [ ] **Step 2:** Salt-okunur uç kontrolü (doktor token'ı): `POST /api/m/rapor/tur-onerisi` sahte metinle → 200 ve doğru kod; bir hastanın `GET /hastalar/<id>/belgeler` → 200, yalnız sayı yazdır (öğe sayısı, `kaynak` dağılımı). **Gerçek veritabanına sahte hasta/rapor yazılmaz**; yazma yolu Task 5–6 testlerinde `trsm_test`'te doğrulandı.
- [ ] **Step 3:** `uv run pytest -q` ve `cd mobile && npx jest` → hepsi PASS; sayıları kaydet.
- [ ] **Step 4:** README Mobil bölümü: yeni akış, uç noktalar, "gerçek hastayla kullanmadan önce danışman/etik onay" notu. HANDOFF: yapılanlar, açık konular (gerçek OCR ölçülmedi; tür tablolarının OCR metninde doluluk oranı bilinmiyor; kayıt sonrası düzeltme/silme yok; Oracle'a taşınmadı).
- [ ] **Step 5: Commit** `docs: yeni rapor akışı` (yalnız README).
