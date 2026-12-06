# Tür bazlı veritabanı şeması (mevcut OCR Excel'inden) — tasarım

Tarih: 09–10.11.2026 · Proje sahibi: Betül Filiz · Talep eden: danışman hoca

## 1. Amaç ve neden

Danışman hoca, arşivdeki hasta raporlarının **çeşitlerine göre gruplanmasını** ve her çeşit için uygun bir **veritabanı şeması** kurulmasını istedi. Tüm raporlar aynı sütunlarda tutulmayacak; her tür kendi yapısında saklanacak. Bir hastada her tür bulunmak zorunda değil; olanlar eklenir. Amaç analizi kolaylaştırmak.

Bugünkü sistem bütün sayfaları tek bir `ziyaret` yapısına (`ham_mudahale_metni`, `ham_sonuc_metni`) döküyor. Sonuç olarak örneğin risk formunun basılı soruları ("İntihar düşüncesi var mı") da ziyaret notu gibi semptom çıkarımına giriyor.

**Neden yeni OCR yok:** Önce raporları hafif bir modelle baştan OCR'lamak düşünüldü. Ölçümler bunu dışarıda bıraktı: Qwen 4B tahminen ~30 sn/sayfa ile 7.732 sayfa günler sürer; macOS Vision hızlı (~0,4 sn/sayfa) ama proje sahibinin denemesinde el yazısında "korkunç derecede kötü" çıktı. Öte yandan elde zaten OCR'lanmış bir Excel var ve her satırı hangi PDF'in hangi sayfasından geldiğini taşıyor. **Proje sahibinin kararı: yeni OCR yapılmayacak; mevcut Excel türlerine göre parçalanıp yeni şemaya yerleştirilecek. Veritabanı sıfırdan kurulacak.** Öncelik düzgün şema; OCR kalitesi bu işin konusu değil.

## 2. Veri ve bulgular (09–10.11.2026, yalnızca toplu sayılar)

**Kaynaklar**
- PDF'ler: `~/TRSM:MUGLA` (Finder'da `TRSM/MUGLA`) ve `~/TRSM-devamı`. 551 PDF, 7.732 sayfa, %99'u taranmış resim.
- OCR Excel'i: `~/Excel_Toplu/TRSM_Tum_Raporlar_Birlesik.xlsx`. Tek sayfa (sheet), **41.676 satır**, sütunlar `Dosya, Sayfa, Tarih, Müdahale, Sonuç`. Proje sahibi bu Excel'in aynı PDF'lerden üretildiğini doğruladı.

**Excel ↔ PDF eşleşmesi**
- 547 farklı `Dosya` değerinin **hepsi** bir PDF adıyla birebir eşleşiyor (`.pdf` uzantısı ve Unicode NFC normalizasyonu ile). 4 PDF Excel'de yok.
- Her satırda `Sayfa` dolu (1–84). Bir sayfa Excel'de genellikle birden çok satıra bölünmüş (sayfa başına 1–10+ satır). Satır metni kısa: ortanca 46 karakter.
- Eski OCR okuyamadığı yerlere `OKUNAMADI` yazmış.

**Sayfa türü (form) tespiti** — her sayfanın başlığındaki `RH.FR.xxx` doküman kodu:
1. macOS Vision ile her sayfanın üst şeridi okundu (çevrimdışı, 7.732 sayfa ≈ 17 dk) → 5.700 sayfa.
2. Başlık okunamayan sayfada Excel metninde kod geçiyorsa o kod → 155 sayfa.
3. Hâlâ yoksa aynı PDF'teki önceki sayfanın türü (devam sayfası varsayımı) → 1.619 sayfa.
4. Kalan **258 sayfa (%3,3) belirsiz** (çoğu başlığı okunamayan PDF ilk sayfası).
- Vision ile Excel kodunun ikisinin de bulunduğu sayfalarda yalnızca 8 çelişki var.

**Son tür dağılımı**

| Kod | Form | Sayfa | Excel satırı | Excel'deki yapı (alan envanterinden) |
|---|---|---|---|---|
| RH.FR.005 | Hasta Takip Formu | 3.309 | 20.980 | tarih + müdahale + sonuç notu (bugünkü `ziyaret`) |
| RH.FR.001 | Bakım Planı – Değerlendirme | 1.469 | 4.496 | 5 sütunlu tablo (Mevcut Durum, Amaç/Hedef, Strateji/Müdahale, Sorumluluk/Zaman, Sonuç) iki sütuna sıkışmış |
| RH.FR.002 | Hasta Bilgi Formu | 1.085 | 3.945 | etiket: değer (cinsiyet, doğum tarihi, eğitim, medeni durum, meslek, gelir, barınma, öykü; ayrıca TC, ev/cep telefonu) |
| RH.FR.004 | Risk Değerlendirme ve Yönetim Planı | 1.015 | 8.269 | ~30 basılı soru + EVET/HAYIR (intihar, başkalarına zarar, ihmal, istismar bölümleri) |
| RH.FR.003 | Kilo Takip | 299 | 1.690 | tarih + boy + kilo |
| RH.FR.006 | Ev Ziyareti | 204 | 820 | tablo: hasta adı, telefon, adres, tarih, görüşülen kişi, kapsam, bakım planı, öneri |
| RH.FR.009 | bilinmiyor | 53 | 177 | etiket bulunamadı |
| RH.FR.010 | Psikoeğitim Katılım | 36 | 99 | eğitim konuları, değerlendirme |
| RH.FR.008 | bilinmiyor | 2 | 32 | — |
| F-TRSM-07 | Gezici Ekip (2011) | 2 | 4 | — |
| — | belirsiz | 258 | 1.164 | — |

Bir PDF'te ortalama 3–5 farklı tür var; tür bazlı şema gerçek bir ihtiyaç.

## 3. Hedefler, hedef olmayanlar, istenmeyen sonuçlar

**Hedefler**
- Excel'in **her satırı** bir hastaya, bir belgeye (PDF + sayfa) ve bir türe bağlanır. Hiçbir satır sessizce kaybolmaz; türü belirsiz olanlar "belirsiz" olarak kayıtlı kalır.
- Ortak omurga + **her tür için kendi tablosu**. Hastada olmayan türün satırı açılmaz.
- Türü bilinen alanlar (risk cevapları, boy/kilo, hasta bilgi alanları, takip notları) ayrıştırılarak kendi sütunlarına yazılır.
- Mevcut analiz (ilaç istatistiği, semptom benzerliği, mobil API, demo) yeni veritabanıyla çalışır; testler geçer.

**Hedef olmayanlar**
- Yeni OCR (Vision, Qwen ya da başka model). Yalnızca sayfa türü için Vision başlık okuması kullanılır; bu zaten yapıldı.
- OCR metnini düzeltmek, `OKUNAMADI` hücreleri doldurmak.
- 009, 008, F-TRSM-07 türlerinin alanlarını ayrıştırmak (ham satır olarak saklanırlar).
- Sunucuya taşıma, mobilde tür bazlı ekranlar.

**İstenmeyen sonuçlar (anti-goal)**
- Ad, soyad, TC, telefon, adres gibi kimlik bilgilerinin tür tablolarına girmesi.
- Gerçek hasta içeriğinin ya da dosya adlarının Claude'a gösterilmesi (CLAUDE.md gizlilik kuralı). Claude yalnızca toplu sayılara bakar; doğrulamayı proje sahibi kendi ekranında yapar.
- Eski veritabanının geri dönülemez biçimde silinmesi.
- Ayrıştırılamayan metnin yanlış alana "doğruymuş gibi" yazılması. Emin olunmayan değer boş kalır, ham satır her zaman saklıdır.

## 4. Kısıtlar

- Yerel makine: Apple M1, 8 GB. İnternet yavaş (~47 KB/sn): yeni büyük bağımlılık yok. Mevcut ortamda `pandas` var; PDF okuma macOS PDFKit/Vision ile (Swift), `pymupdf` kullanılmaz.
- PostgreSQL 16, yerel Docker, `127.0.0.1:5434`. Şema `trsm/schema.sql`. Testler `trsm_test` veritabanında ayrı şemada çalışır; yeni testler sahte veriyle yazılır.
- Gizlilik: gerçek veri yalnızca yerelde. Betiklerin ekrana yazdığı her şey toplu sayı olmalı. Sayfa sayfa eşleme gibi yol içeren ara dosyalar git dışında tutulur.
- Ön çalışma betikleri şu an geçici klasörde (`baslik.swift`, `birlesik_tur.py`, `alan_envanteri.py`); kalıcı olanlar repoya taşınacak.

## 5. Kararlar (proje sahibiyle konuşuldu)

1. **Kaynak mevcut Excel**, yeni OCR yok.
2. **Sayfa türü** yukarıdaki dört kademeli kuralla belirlenir (Vision başlığı → Excel metnindeki kod → önceki sayfa → belirsiz). Kural ve kaynağı her sayfa için saklanır.
3. **Veritabanı sıfırdan** yeni şemayla kurulur ve eskisinin yerine geçer.
4. **Öncelik düzgün şema.** Alanların bir kısmı boş kalsa bile şema eksiksiz ve doğru kurulmalı; ileride daha iyi OCR gelirse aynı tablolara yazılabilmeli.

## 6. Önerilen şema (benim kararım; proje sahibi itiraz edebilir)

**Ortak omurga**
- `hasta` — kaynak klasör/PDF anahtarı, cinsiyet, doğum tarihi (bugünkü alanlarla aynı anlam ve biçim; analiz kodu bunlara bağlı).
- `belge` — bir PDF içinde art arda gelen aynı türdeki sayfa grubu: `hasta_id`, `form_kodu`, kaynak PDF, ilk/son sayfa, tarih (varsa).
- `belge_sayfa` — her PDF sayfası: `belge_id`, sayfa no, `tur_kaynagi` (`vision_baslik` / `excel_kod` / `onceki_sayfa` / `belirsiz`).
- `ham_satir` — Excel'in her satırı aynen: `belge_sayfa_id`, sıra, tarih, sol metin (Müdahale), sağ metin (Sonuç). Tür tabloları buradan türetilir; izlenebilirlik için saklanır.
- `form_turu` — kod → ad sözlüğü (009, 008 için "bilinmiyor").

**Tür tabloları** (her biri `belge_id`'ye bağlı)
- `hasta_takip_notu` (005) — tarih, müdahale, sonuç. Klinik notların ana kaynağı.
- `bakim_plani_satiri` (001) — tarih, mevcut durum, amaç/hedef, strateji/müdahale, sorumluluk, sonuç. Sıkışmış sütunlar ayrıştırılabildiği kadar ayrılır; ayrılamayan metin "ayrıştırılmamış" alanında kalır.
- `hasta_bilgi` (002) — cinsiyet, doğum tarihi, eğitim, medeni durum, meslek, gelir, barınma, kimlerle yaşadığı, aile ve madde öyküsü, tanı. **Kimlik alanları yok.**
- `risk_cevabi` (004) — uzun biçim: `belge_id`, `soru_id`, cevap (`EVET`/`HAYIR`/boş). `risk_sorusu` sözlüğü: ~30 basılı soru ve bölümü (intihar, başkalarına zarar, ihmal, istismar…). Uzun biçim seçildi çünkü soru metinleri OCR'da değişkenlik gösteriyor ve sütun başına bir soru 30+ seyrek sütun demek.
- `kilo_olcumu` (003) — tarih, boy, kilo.
- `ev_ziyareti` (006) — tarih, görüşülen kişi, kapsam, bakım planı, öneri. **Ad, telefon, adres yok.**
- `psikoegitim` (010) — tarih, eğitim konuları, değerlendirme.
- 009, 008, F-TRSM-07 ve belirsiz sayfalar yalnızca `ham_satir`'da kalır.

**Analiz tabloları** (`ziyaret`, `ilac_kullanimi`, `semptom_kaydi`)
- Analiz kodu bunlara bağlı; isim ve anlam korunur.
- **Değişiklik:** `ziyaret` artık bütün Excel satırlarından değil, yalnızca klinik not türlerinden (005 takip notları ve 001 bakım planı satırları) türetilir. Risk soruları, hasta bilgi etiketleri, kilo satırları semptom/ilaç çıkarımına girmez. Bu, analiz sonuçlarını değiştirir (amaçlanan bir iyileştirme); eski ve yeni sayılar raporlanır.
- İlaç ve semptom çıkarımı mevcut kodla yeniden çalıştırılır; semptom indeksi ve tedavi geçiş istatistikleri yeniden üretilir.

## 7. Diğer varsayımlar (benim kararım)

- **Bir PDF = bir hasta** (Excel'deki `Dosya` = PDF adı; bugünkü `hasta.dosya_adi` ile aynı). Bugünkü `hasta_dosya` / `patient_consolidation` birleştirmeleri (aynı hastanın birden çok PDF'i) yeni yapıda da uygulanır.
- **Kimlik bilgisi:** tür tablolarına alınmaz. `ham_satir` yerel veritabanında ham metni taşır (bugünkü `ziyaret.ham_*` ile aynı durum); TC/telefon/ad etiketli satırların değer kısmı `deidentification.py` ile maskelenir.
- **Belirsiz 258 sayfa** `belirsiz` türüyle saklanır; ileride proje sahibi elle ya da kurala ekleme yaparak türe atayabilir.
- **Önceki sayfa varsayımı doğrulanır:** bu kuralla türü atanan sayfalardan rastgele ~30 tanesi (PDF yolu, sayfa, atanan tür) proje sahibinin masaüstüne bir listeyle verilir; proje sahibi PDF'lere bakıp doğru/yanlış sayısını söyler. Hata oranı yüksekse kurala gövde anahtar kelimesi kontrolü eklenir.
- **Geçiş:** eski veritabanı `scripts/yedek_al.sh` ile yedeklenir; yeni şema ayrı bir veritabanında (`trsm_v2` gibi) kurulur, sayılar doğrulanır, sonra `DATABASE_URL` yenisine çevrilir. `run_pipeline(overwrite=True)` yeni yapıda da açık onay ister.
- **Yükleme tekrarlanabilir:** tek komut Excel + tür eşlemesinden veritabanını baştan kurar; aynı girdiyle aynı sonucu verir.

**Gözden geçirme sonrası kararlar (benim kararım; mevcut davranışı korumak esas alındı)**
- **Demografi önceliği:** `manual_review` (elle doğrulanmış, `import_manual_demographics.py` ve `APPROVED_FILENAME_ALIASES`) > `hasta_bilgi` (002) tablosundan ayrıştırılan > eski regex çıkarımı (`run_demographic_extraction`). Elle inceleme çalışma kitabı yükleme komutunun girdisidir; yoksa komut uyarır ama durmaz. `*_kaynagi` alanları hangi kaynağın kullanıldığını yazar.
- **`hasta` birimi ve adı:** bugünkü davranış aynen korunur. Önce PDF başına hasta, ardından bugünkü birleştirme (`patient_consolidation`) uygulanır; `hasta.dosya_adi` bugün neyi taşıyorsa onu taşır ve mobil/demo ekranları değişmez. Hastanın adının omurgada tutulup tutulmaması ayrı bir gizlilik kararıdır, bu işin kapsamı dışındadır. Kimlik testi yalnızca tür tablolarını kapsar.
- **`ziyaret` birimi:** bugünkü gibi **Excel satırı başına bir ziyaret**, yalnızca 005 ve 001 türü sayfalardan. Metin alanları bugünkü gibi ham sol/sağ metindir (`ham_mudahale_metni` = Müdahale, `ham_sonuc_metni` = Sonuç). Alan envanterinde basılı etiket olduğu görülen satırlar (örneğin "AMAÇ/HEDEF", "STRATEJİ VEYA MÜDAHALELER", "YAYIN TARİHİ", "REVİZYON TARİHİ", "RH FR", "OKUNAMADI") ziyarete alınmaz; etiket listesi kodda açıkça tutulur ve testlenir. Tarih ileri doldurma belge sınırını aşmaz.
- **Excel dışı veri taşınır:** `kullanici` tablosu (mobil hesaplar, şifre hash'leri) ve varsa `mobil_anonim` kaynaklı `ANON-…` kayıtları eski veritabanından yenisine kopyalanır. `DATABASE_URL` değiştiğinde mobil giriş çalışmaya devam etmelidir.
- **Önceki-sayfa doğrulaması kapı değildir:** yükleme hemen yapılır. Doğrulamada hata oranı %10'u aşarsa kurala gövde anahtar kelimesi kontrolü eklenir ve yükleme baştan tekrarlanır (yükleme tekrarlanabilir olduğu için maliyeti düşük).

## 8. Başarı ölçütleri

- Excel satır toplamı (41.676) = `ham_satir` satır sayısı. 547 PDF'in hepsi `hasta`/`belge`'de.
- Her `belge_sayfa`'nın türü ve tür kaynağı dolu; dağılım bu belgedeki tabloyla tutarlı.
- Tür tabloları dolu ve sayıları raporlanıyor: örneğin `risk_cevabi`'nda kaç soru eşleşti, kaç cevap EVET/HAYIR/boş; `kilo_olcumu`'nda kaç geçerli boy/kilo.
- Kimlik alanı içeren sütun yok (test ile kontrol).
- Mevcut testler (gerekiyorsa yeni şemaya uyarlanarak) ve yeni testler geçer; demo ve mobil API yeni veritabanıyla açılıyor, örnek bir semptom sorgusu sonuç döndürüyor.
- Önceki-sayfa doğrulamasında hata oranı raporlanmış.
- Eski ve yeni sistemde ziyaret, ilaç ve semptom kayıt sayılarının karşılaştırması raporlanmış.

## 9. Builder'a bırakılanlar

- Tür tablolarının tam sütun adları ve tipleri; her tür için ayrıştırma kuralları (alan envanteri betiği yardımıyla, yalnızca toplu sayılarla).
- `belge` gruplama ayrıntısı (aynı türden ardışık sayfalar tek belge mi, sayfa başlığındaki "Sayfa n/m" kullanılabilir mi).
- Bakım planı sıkışmış sütunlarının ayrıştırma yöntemi.
- Dosya/modül düzeni, Swift başlık aracının repoya nasıl konacağı, yükleme komutunun arayüzü.
- Test verisi (sahte Excel satırları) ve test stratejisi.

## 10. Açık riskler

- Önceki-sayfa varsayımı 1.619 sayfa için yanlış tür atamış olabilir (doğrulama adımı var).
- Bakım planındaki 5 sütun Excel'de 2 sütuna sıkışmış; bazı alanlar ayrılamayabilir.
- `OKUNAMADI` ve OCR hataları alan değerlerini eksik bırakır; bu iş bunları düzeltmez.
- Hasta bilgi formundaki alanların yeri formdan forma kayabilir; eşleşme oranı düşük çıkabilir.
- `docs/devam_prompt_2026-08-31.md` git'te gerçek bir hasta adı içeriyor; ayrı bir temizlik işi olarak ele alınmalı (bu tasarımın parçası değil).
