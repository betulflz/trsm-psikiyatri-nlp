# Yeni rapor akışı: mobilden çekilen raporu türüne göre kaydetmek — tasarım

Tarih: 11.11.2026 · Proje sahibi: Betül Filiz · Önceki iş: `2026-11-09-tur-bazli-sema-ocr-design.md` (tür bazlı şema, `trsm_v2`)

## 1. Amaç ve neden

Tür bazlı şema (`trsm_v2`) eski arşivi form türlerine göre (RH.FR.001 … 010) ayrı tablolara yerleştirdi. Ama mobil uygulamadan yeni çekilen bir rapor hâlâ eski, türsüz akışa gidiyor (`POST /api/m/kayit/anonim`): yeni bir `ANON-…` hasta açılıyor ve yalnızca `hasta`, `ziyaret`, `ilac_kullanimi`, `semptom_kaydi` tablolarına yazılıyor. Form türü hiç belirlenmiyor, `belge` / `belge_sayfa` / tür tablolarına hiçbir şey girmiyor.

**Proje sahibinin isteği:** Doktor bir raporu telefonla çekip OCR'lattığında rapor **ait olduğu rapor türüne göre** veritabanında doğru yere eklensin. Ekranda türün belirlendiği belli olsun ("RH.FR.001 — Bakım Planı – Değerlendirme" başlığı altında OCR metni). Asıl amaç **veritabanı mimarisinin ve işlemlerinin doğru kurulması**; böylece veritabanı eski arşivle aynı mantıkta büyür. Sonuç hocaya yerel kurulumda gösterilecek.

## 2. Hedefler, hedef olmayanlar, istenmeyen sonuçlar

**Hedefler**
- Mobilde hasta seçme ya da yeni hasta kaydetme, sonra o hastaya rapor ekleme.
- Bir formun birden çok sayfası arka arkaya çekilip **tek rapor (tek belge)** olarak kaydedilir.
- Sistem rapor türünü kendisi bulur (RH.FR.001 … 010 ya da **"Diğer belge"**); **doktor türü değiştirebilir**; onaylayınca kaydedilir.
- Kayıt, Excel'den kurulan şemayla aynı tablolara aynı kurallarla yazılır: `belge`, `belge_sayfa`, ham metin, türün tablosu (`bakim_plani_satiri`, `hasta_bilgi`, `risk_cevabi`, `kilo_olcumu`, `ev_ziyareti`, `psikoegitim`, `hasta_takip_notu`), klinik formlarda (005, 001) ayrıca `ziyaret` + ilaç + semptom.
- Hastanın dosyasında raporlar tür başlığıyla listelenir.

**Hedef olmayanlar**
- **OCR'ın hızı, modeli ve kalitesi.** OCR modeli ve sunucu ileride değişecek (danışman GPU'lu sunucu temin edecek). Bugünkü OCR kuyruğu (`trsm/mobile_api/ocr.py`) olduğu gibi kullanılır. **Gerçek bir OCR testi yapılmayacak** (proje sahibinin açık isteği); testler sahte okuyucu ile yazılır.
- Eski verideki zayıf ayrıştırmayı düzeltmek (örn. `risk_cevabi` belge başına ~1,7 cevap, `ev_ziyareti` 135 belgeden 31 kayıt). Ayrı iş.
- `belirsiz` kalan 1308 eski sayfanın gözden geçirilmesi. Ayrı iş.
- "Diğer belge"yi alt türlere (epikriz, engelli raporu, el yazısı not…) bölmek. Şimdilik tek tür.
- Tür bazlı ayrıntılı ekranlar (risk cevap tablosu, kilo grafiği…). Şimdilik tür başlığı + metin yeterli.
- Oracle sunucusuna taşıma. Akış yerelde (`trsm_v2`) çalışacak.

**İstenmeyen sonuçlar (teknik olarak çalışsa bile başarısızlık sayılır)**
- Yeni rapor türsüz kaydedilir ya da yanlış türün tablosuna doktorun onayı olmadan girer.
- Rapor metninde ya da tür tablolarında hastanın adı, TC'si, telefonu kalır.
- Aynı rapor iki kez kaydedilir (çift tıklama, ağ tekrarı) ve analizde iki kez sayılır.
- Eski arşiv verisi (Excel'den gelen kayıtlar) değişir ya da bozulur.
- Yeni akış, eski `trsm_v2` kurulum betiğini (`run_typed_pipeline.py`) bozar.

## 3. Kullanıcı akışı (proje sahibi onayladı, taslak: `.superpowers/brainstorm/.../akis.html`)

1. **Hasta:** Doktor hastayı listeden arar/seçer. Hasta yoksa **"Yeni hasta kaydet"**: ad-soyad, doğum tarihi, cinsiyet.
2. **Sayfaları çek:** Bir formun sayfaları arka arkaya çekilir; her sayfada bugünkü karartma ekranı (`MaskeEditoru.tsx`) kullanılır. Hepsi tek rapor olur.
3. **Sonuç ve tür:** OCR bitince üstte tür başlığı ("RH.FR.001 — Bakım Planı – Değerlendirme" ya da "Diğer belge"), türün nasıl bulunduğu ("başlıktan bulundu" / "bulunamadı"), **"Türü değiştir"** seçeneği (RH.FR.001…010, F-TRSM-07, Diğer belge) ve sayfa sayfa düzenlenebilir metin.
4. **Onay:** Rapor tarihi (varsayılan bugün, değiştirilebilir, ileri tarih olamaz), "Metni kontrol ettim, kimlik bilgisi yok" kutusu, **Kaydet**. Kaydedince hastanın dosyasında tür başlığı altında görünür.

## 4. Proje sahibinin kararları

| Konu | Karar |
|---|---|
| Form dışı belgeler (epikriz, engelli raporu, el yazısı not, ilaç doz kağıdı…) | Tek bir **"Diğer belge"** türü. Yalnız metin saklanır, forma ayrıştırılmaz. |
| Hasta bağlantısı | Rapor **kayıtlı bir hastaya** bağlanır; hasta ilk kez geliyorsa önce hasta kaydı yapılır. |
| Hasta kimliği | **Ad-soyad** ile kaydedilir (listede bulunabilsin diye). |
| Çok sayfalı form | Sayfalar arka arkaya çekilir, **tek rapor**. |
| Tür yanlışsa | **Doktor değiştirebilir.** |
| OCR | Test edilmeyecek; mevcut kuyruk kullanılır; hız ve model kapsam dışı. |
| Kapsam | Yalnız yeni rapor akışı; eski verinin yeniden ayrıştırılması yok. |

## 5. Gizlilik (KVKK) — değişen ve değişmeyen

- **Değişen:** Mevcut mobil akış hastayı anonim tutuyordu (`ANON-…`, yalnız doğum yılı). Yeni akışta hasta **ad-soyad ve tam doğum tarihiyle** `hasta` tablosunda durur. Bu, eski arşivdeki durumla aynıdır (`hasta.dosya_adi` zaten arşiv klasör adını taşıyor) ama mobil akış için yeni bir karardır. **Gerçek hastayla kullanılmadan önce danışman ve etik kurul onayı gerekir**; bu belge onu varsaymaz.
- **Değişmeyen:**
  - Kimlik yalnız `hasta` tablosunda durur. Rapor metni, `ham_satir` ve bütün tür tabloları kimlik bilgisi içermez.
  - Telefonda karartma, sunucuda otomatik temizlik (`trsm.deidentification.deidentify`), doktor onayı kutusu korunur. Kayıttan önce temizlik sunucuda **yeniden** yapılır (doktor metni düzenlemiş olabilir).
  - Ek olarak: seçili hastanın **kendi adı ve soyadı** metinde geçiyorsa (etiketsiz bile olsa) maskelenir; çünkü artık sunucu bu adı biliyor.
  - Fotoğraf sunucuda saklanmaz (bugünkü gibi yalnız bellekte). Qwen'in ham çıktısı saklanmaz.
  - Gerçek veri Oracle sunucusuna gitmez.

## 6. Veritabanı tasarımı (mevcut `trsm/schema.sql` üzerine)

Eski arşivle **aynı tablolar** kullanılır; yeni tablo yalnız zorunluysa eklenir. Şema değişiklikleri hem yeni kurulumda (`schema.sql`) hem mevcut `trsm_v2`'de çalışmalı (eklemeli, `IF NOT EXISTS` / varsayılan değerli sütunlar); `trsm_v2` yeniden kurulmadan uygulanabilmeli.

**`hasta`**
- Yeni hasta: `dosya_adi` = ad-soyad (listede bu gösteriliyor, `queries.list_patients`), `dogum_tarihi` `GG.AA.YYYY` (bugünkü `calculate_age_at_visit` biçimi), `cinsiyet` "Kadın"/"Erkek", kaynak sütunları `mobil`.
- **Sorun:** `dosya_adi` şu an `UNIQUE NOT NULL`. Aynı ad-soyadlı iki farklı hasta olabilir. Builder'ın çözmesi gereken: benzersizliği bozmadan aynı adlı ikinci hastaya izin vermek (örn. ayrı `ad_soyad` sütunu ve `dosya_adi`'nın tekil bir etiket olması, ya da benzersizliğin `dosya_adi` yerine başka bir anahtara taşınması). Mevcut listeleme ve demo ekranları değişmeden çalışmalı.
- Aynı ad-soyad + doğum tarihiyle hasta zaten varsa kayıt sırasında doktor uyarılır (çift hasta açılmasın).

**`belge`** (bir rapor)
- `hasta_id`, `form_kodu`, `tarih` (doktorun onayladığı rapor tarihi), `ilk_sayfa`=1, `son_sayfa`=sayfa sayısı.
- `kaynak_dosya_adi` NOT NULL: mobil kayıtlarda dosya adı yoktur; tekil ve kimliksiz bir değer yazılır (örn. `mobil:<belge_id veya uuid>`). Hasta adı buraya yazılmaz.
- Eklenecek bilgiler: kaynak (`excel` / `mobil`), kaydeden kullanıcı (`kullanici.id`), kayıt zamanı, **türün nasıl belirlendiği** (sistem buldu ve doktor onayladı / doktor değiştirdi), sistemin önerdiği tür (doktor değiştirdiyse ikisi de saklanır — tür kurallarının doğruluğu ileride buradan ölçülür).
- **"Diğer belge"**: `form_turu` sözlüğüne yeni bir kod eklenir (önerim `DIGER`, ad "Diğer belge"). Eski arşivdeki türü bilinmeyen belgeler (`form_kodu` NULL, "belirsiz") **değişmez**: "belirsiz" = türü bilinmiyor, "Diğer belge" = doktor form olmadığını onayladı. İkisi karışmamalı.

**`belge_sayfa`**
- Her çekilen sayfa bir satır, sıra numarasıyla. `tur_kaynagi` CHECK kısıtı şu an 5 değer alıyor (`vision_baslik`, `excel_kod`, `govde_kelime`, `onceki_sayfa`, `belirsiz`); mobil için gerekli değer(ler) eklenir (örn. doktorun onayladığı tür).

**Ham metin**
- Doktorun onayladığı, temizlenmiş metin `ham_satir`'a yazılır (sayfa başına satır satır; `sol_metin` = satır, `sag_metin` boş olabilir). Her türde saklanır, "Diğer belge" dahil. Ayrıştırma ileride düzelirse tür tabloları bu metinden yeniden üretilebilmeli.

**Tür tabloları**
- `typed_loading._load_document` içindeki türe özel yazım mantığı **yeniden kullanılır**, kopyalanmaz: aynı ayrıştırıcılar (`split_sections`, `parse_patient_info`, `parse_risk_rows`, `parse_weight_rows`), aynı maskeleme (`_mask`), aynı kurallar (`ev_ziyareti.gorusulen_kisi` yalnız yakınlık derecesi). Builder bu mantığı Excel'e bağlı olmayan, tek bir belge alıp yazan bir fonksiyona ayırır; Excel kurulumu da bu fonksiyonu kullanmaya devam eder ve sonuçları değişmez (mevcut testler + `trsm_v2` sayıları aynı kalmalı).
- 002 (Hasta Bilgi) belgesinden çıkan doğum tarihi/cinsiyet, mobil akışta `hasta` tablosunun üzerine **yazılmaz**: hastanın kimliğini doktor kayıtta zaten girdi. (Excel'de yalnız kesin türlü 002'den alınıyordu; burada gerek yok.)
- 005 ve 001 (`CLINICAL_FORMS`): her metin satırı bir `ziyaret`; 005'te ayrıca `hasta_takip_notu`. Bu ziyaretlerden ilaç (`extract_medications_from_text`) ve semptom (`split_into_phrases` + `is_probable_symptom`) çıkarılır — bugünkü `anonymous_record.py` ile aynı fonksiyonlar. Böylece yeni raporlar ilaç istatistiğine girer.
- Diğer türlerde `ziyaret` yazılmaz (Excel kurulumuyla aynı davranış).
- Bütün kayıt **tek işlem (transaction)**: bir adım hata verirse hiçbir şey yazılmaz.

**Çift kayıt koruması:** Mobil her kayda bir istek kimliği gönderir; aynı kimlikle ikinci istek yeni belge oluşturmaz, ilk kaydın sonucunu döner.

**Semptom araması:** Yeni semptomlar `data/symptom_index.npz` yeniden üretilene kadar benzerlik aramasında görünmez (bugünkü bilinen sınırlama, HANDOFF'ta yazılı). Bu iş bunu değiştirmez; ilaç istatistiği ve hasta dosyası ise anında güncellenir.

## 7. Tür belirleme

Sırayla (ilk sonuç veren kazanır):
1. **OCR metnindeki form kodu:** İlk sayfanın metninde `RH.FR.xxx` deseni (Excel için yazılan `page_types._CODE_PATTERN`, OCR boşluk/nokta bozulmalarına dayanıklı). Birden çok sayfada farklı kod geçerse ilk sayfanınki önerilir.
2. **Gövde kelimeleri:** `page_types._page_body_code` (bugün 11.11.2026'da 20 örnekte 10/10 doğru çıkan kural; 003 imzası kaldırıldı).
3. Hiçbiri yoksa **"Diğer belge"** önerilir.

Sayfalar zaten doktorun gruplamasıyla tek belge olduğundan "önceki sayfanın türü" tahminine gerek yoktur; bütün sayfalar belgenin türünü alır. Öneri her zaman doktorun onayından geçer; doktor istediği türü seçebilir.

## 8. API (mobil, `/api/m/*`, Bearer token, `CLINICAL_ROLES`)

Önerilen uç noktalar (adlar builder'a kalmış, mevcut adlandırmaya uyulmalı):
- **Hasta oluştur:** ad-soyad, doğum tarihi, cinsiyet → hasta kimliği. Aynı ad + doğum tarihi varsa uyarı ve mevcut hastanın kimliği döner (doktor isterse yine de yeni açabilir).
- **Hasta listesi/arama:** mevcut `GET /hastalar` yeterli olabilir; büyük listede ad araması gerekirse eklenir.
- **OCR:** mevcut `POST /rapor/ocr` + `GET /rapor/ocr/<is_id>` sayfa başına aynen kullanılır. Sonuç cevabına tür önerisi eklenebilir ya da tür önerisi ayrı bir uç noktada tüm sayfalar için verilir (builder seçer).
- **Rapor kaydet:** hasta kimliği, sayfa metinleri (sırayla), seçilen tür, sistemin önerdiği tür, rapor tarihi, kimlik onayı, istek kimliği → belge kimliği ve özet (kaç satır hangi tabloya yazıldı, kaç ilaç/semptom çıktı, temizlikte kaç öğe maskelendi). Bugünkü sınırlar korunur (20 sayfa, sayfa başına 20.000 karakter, toplam 100.000, 512 KB).
- **Hastanın raporları:** hastanın belgeleri, her biri için tür kodu + tür adı, tarih, sayfa sayısı, kaynak (arşiv/mobil); bir belgenin metni. Hem eski arşiv belgeleri hem yeni mobil belgeler listelenir.

Eski `POST /kayit/anonim`: mobil artık kullanmaz. Uç nokta kaldırılır ya da kapatılır (builder karar verir, ama yeni kayıtların türsüz yazılabileceği bir yol açık kalmamalı). İlgili testler buna göre güncellenir.

## 9. Mobil (Expo, `mobile/src/features/`)

- `yeni-hasta/` akışı bugün kimlik adımı (yaş, cinsiyet) → rapor adımı (fotoğraf, karartma, OCR, metin) → anonim kayıt şeklinde. Yeni akışa uyarlanır: hasta seç/oluştur → çok sayfa çek + karart → OCR (sayfa başına, bugünkü yoklama ile) → tür başlığı + türü değiştir + metin düzenleme → tarih + onay → kaydet.
- Hasta dosyası ekranı (`dosya-detay/`): raporlar tür başlığıyla listelenir; rapora dokununca metni açılır.
- Görünüm sade kalır; mevcut bileşen ve stil kullanılır.
- Mobil testleri (jest) güncellenir. Gerçek telefonda deneme bu işin şartı değil (proje sahibi OCR testi istemedi), ama yerel sunucuya karşı bir uçtan uca deneme (sahte OCR okuyucuyla) iyi olur.

## 10. Kısıtlar

- Python 3.12 / `uv`, Flask (`demo_server.py`), PostgreSQL 16 (yerel Docker, `127.0.0.1:5434`, `trsm_v2`), Expo SDK (mobile).
- Testler `uv run pytest` (şu an 370) ve mobil jest; her test `trsm_test`'te ayrı şemada.
- **Claude gerçek hasta verisini okumaz/yazdırmaz** (CLAUDE.md). Doğrulama sahte hasta ve sahte metinlerle, veritabanında yalnız sayılarla yapılır.
- Eski arşiv verisi (`trsm_v2`'deki Excel kaynaklı kayıtlar) değişmemeli; şema değişikliği sonrası `scripts/compare_databases.py` sayıları aynı kalmalı.

## 11. Başarı ölçütü

- Sahte bir hasta oluşturulup ona sahte OCR metniyle bir RH.FR.001 raporu kaydedildiğinde: `belge` (form_kodu RH.FR.001, kaynak mobil), sayfa sayısı kadar `belge_sayfa`, metin `ham_satir`'da, `bakim_plani_satiri`'da satır(lar), `ziyaret`+ilaç+semptom kayıtları oluşur; hastanın dosyasında "RH.FR.001 — Bakım Planı – Değerlendirme" başlığıyla görünür.
- Her RH türü ve "Diğer belge" için benzer bir test; doktorun türü değiştirdiği durumda seçilen tür kullanılır ve önerilen tür ayrıca saklanır.
- Kimlik testi: hastanın adı, soyadı, TC ve telefon metinde geçse bile `hasta` dışındaki hiçbir tabloda bulunmaz.
- Aynı istek kimliğiyle iki kayıt → tek belge.
- `run_typed_pipeline.py` ile kurulan `trsm_v2` sayıları değişmez; bütün testler geçer.

## 12. Netleştirilen noktalar (gözden geçirme sonrası)

1. **Ortam:** `.env` `DATABASE_URL` 11.11.2026'da **`trsm_v2`'ye çevrildi** (proje sahibinin onayıyla); indeks ve istatistikler yeniden üretildi, yerel sunucu yeniden başlatıldı. HANDOFF'un eski bölümleri bunu henüz yansıtmıyorsa en alttaki "11.11.2026 — GEÇİŞ YAPILDI" bölümü geçerlidir. Plan, yerel `trsm_v2`'ye karşı bir duman testiyle biter.
2. **Arşiv hastaları da seçilebilir.** Proje sahibi "daha önce kayıtlı bir hastaya" dedi; bu, Excel'den gelen 434 hastayı da kapsar. Sonuçları:
   - Arşiv hastasında `dosya_adi` klasör adıdır; "hastanın kendi adını maskele" bu değerle (ve varsa yeni `ad_soyad`) yapılır, en iyi çabayla.
   - Çift hasta kontrolü doğum tarihi yoksa yalnız ad ile uyarır.
   - Hasta listesi bugün de arşiv adlarını gösteriyor; bu iş bunu değiştirmez.
3. **Mobil kayıtlar `trsm_v2` yeniden kurulumunda korunmalı.** (Claude'un kararı: doktorun girdiği veri kaybolamaz.) `run_typed_pipeline.py --overwrite` şu an hedefi silip yalnız kullanıcıları ve `ANON-` hastaları eski veritabanından taşıyor. Plan: mobil kaynaklı hasta/belge/sayfa/ham satır/tür tablosu/ziyaret/ilaç/semptom kayıtlarının tanınması (bkz. §6 `belge` kaynak sütunu) ve yeniden kurulumda yeni veritabanına aktarılması, testleriyle. Kurulum, legacy verilmemişken mobil kayıt içeren hedefi silmeyi reddetmeli (bugünkü `kullanici`/ANON korumasıyla aynı mantık).
4. **OCR metnini satırlara bölmek** (Claude'un kararı; OCR çıktısının biçimi bu işin konusu değil, ham metin her zaman saklanır, tür tabloları en iyi çaba):
   - Sayfa metni satırlara bölünür. Bir satır `EVET`/`HAYIR` (ya da ☑/☐ işaretli seçenek) ile bitiyorsa son kelime `sag`, kalanı `sol` olur; böylece `parse_risk_rows` cevapları bulur. Diğer satırlarda `sag` boştur.
   - 005/001'de **ziyaret = tarihle başlayan satırdan sonraki tarihe kadar olan satırlar**; tarih yoksa sayfanın tamamı tek ziyarettir. Ziyaret tarihi satırdaki tarih, yoksa doktorun onayladığı rapor tarihidir. Böylece bir not birden çok ziyarete bölünmez; ilaç adı ve dozu aynı ziyarette kalır.
   - Bu uyarlamalar Excel kurulumunun sonuçlarını değiştirmez (Excel zaten iki sütunlu); `trsm_v2` sayılarıyla doğrulanır.
   - Tür tablolarının gerçek OCR metninde ne kadar dolduğu ölçülmez (OCR testi yok); ileride gerçek OCR ile ölçülür.
5. **Kaydedilmiş raporu düzeltme/silme bu işte yok** (Claude'un kararı). Tür, kayıttan önce doktor tarafından değiştirilir. Kayıttan sonra düzeltme ve silme ayrı bir iş; şema bunu engellememeli (bir belgeye bağlı bütün satırlar `belge_id` / `ziyaret_id` üzerinden bulunabilmeli).

## 13. Builder'a kalanlar

Uç nokta adları ve JSON alanları; `hasta` benzersizlik sorununun çözüm biçimi; yeni sütun/kısıt adları; `_load_document`'ın nasıl ayrılacağı; tür önerisinin OCR cevabında mı ayrı uç noktada mı döneceği; mobil ekranların bileşen yapısı; eski anonim uç noktanın kaldırılması mı kapatılması mı.
