# TRSM İlaç Analiz Demosu

Geçmiş ziyaret kayıtlarındaki semptom benzerliği ile yaş ve cinsiyet profilini
birlikte kullanan, yerel istatistiksel ilaç-kayıt özeti demosu.

## Hoca için çalıştırma

> Not: Tek tık dağıtım paketi (`Baslat.bat` / `Baslat.command`) henüz
> PostgreSQL'e uyarlanmadı; şimdilik eski SQLite sürümüyle oluşturulmuş paket
> içindir.

Dağıtım zipini tamamen bir klasöre çıkarın ve Windows'ta `Baslat.bat`, macOS'ta
`Baslat.command` dosyasını çalıştırın. Ayrıntılı, teknik olmayan yönergeler
paketteki `KURULUM.txt` dosyasındadır.

Uygulama yerel olarak `http://127.0.0.1:8765` adresinde açılır. Qwen/Ollama
kurulu değilse ana analiz çalışmaya devam eder; yalnızca Qwen düğmeleri pasif
kalır.

## Veritabanı (PostgreSQL)

Veriler yerel bir PostgreSQL 16 sunucusunda tutulur. Sunucu Docker içinde
çalışır ve yalnızca bu bilgisayardan (`127.0.0.1:5434`) erişilebilir; veri
buluta veya ağa çıkmaz.

İlk kurulum (Docker Desktop açık olmalı):

```bash
cp .env.example .env        # sonra .env içindeki şifreyi değiştirin
docker compose up -d        # PostgreSQL'i başlatır (trsm + trsm_test veritabanları)
```

Bağlantı adresi `.env` içindeki `DATABASE_URL` değerinden okunur; `.env` Git'e
eklenmez. Bütün betikler bu adresi kullanır, farklı bir veritabanı için
`--database-url` verilebilir.

Eski SQLite dosyasından bir kerelik taşıma (dosya salt-okunur açılır, her satır
taşındıktan sonra karşılaştırılır):

```bash
uv run python scripts/migrate_sqlite_to_postgres.py trsm.db
```

Yedek alma ve geri yükleme (riskli bir işlemden önce yedek alın):

```bash
scripts/yedek_al.sh pipeline_oncesi       # yedekler/trsm_<tarih>_pipeline_oncesi.dump
scripts/yedekten_don.sh yedekler/<dosya>.dump
```

### Tür bazlı şema (`trsm_v2`)

Mevcut OCR Excel'i, her PDF sayfasının form türüne (RH.FR.001 … 010) göre ayrı tablolara
(`risk_cevabi`, `kilo_olcumu`, `ev_ziyareti`, `hasta_bilgi` …) bölünerek `trsm_v2` veritabanına
kurulur. Sayfa türü sırayla başlık, Excel kodu, gövde kelimeleri ve (yalnız 004/005'te) önceki
sayfaya şekil benzerliği ile belirlenir; emin olunamayan sayfa `belirsiz` kalır.

```bash
uv run python scripts/run_typed_pipeline.py --excel <excel> --header-csv data/sayfa_basliklari.csv \
  --source-root <pdf_klasoru> --database-url postgresql://.../trsm_v2 \
  --manual-demographics <demografi.xlsx> --legacy-database-url "$DATABASE_URL" [--overwrite]
```

Kurulum ~40 dk sürer. Bittikten sonra `.env` içindeki `DATABASE_URL` `trsm_v2`'yi göstermeli
ve `scripts/build_symptom_index.py` ile `scripts/build_treatment_transition_statistics.py`
yeniden çalıştırılmalıdır. Sayfa türü doğruluğu `scripts/export_page_type_check.py` ile örneklenir.

**Yeniden kurulum (mobil kayıtlar varken):** Kurulumu çalışan veritabanının üzerine değil, **yeni bir
veritabanına** yapın (örn. `trsm_v3`) ve `--legacy-database-url` olarak şu anki `DATABASE_URL`'i verin.
Kullanıcı hesapları ve mobilden kaydedilen hastalar/raporlar oradan taşınır; raporların tür tabloları
güncel ayrıştırıcılarla yeniden üretilir. Sonra `.env`'i yeni veritabanına çevirin. Çalışan veritabanının
üzerine `--overwrite` ile kurarsanız mobil kayıtlar kaybolur (legacy verilmeden kurulum zaten reddedilir).

Testler gerçek veriye dokunmaz: her test `trsm_test` veritabanında kendine ait
boş bir şemada çalışır. Testlerden önce PostgreSQL'in çalışıyor olması gerekir.

## Geliştirici çalıştırması

Geliştirme makinesinde uv ile (PostgreSQL çalışıyor olmalı):

```bash
uv sync --no-dev
uv run python demo_server.py
```

MiniLM modeli proje içindeki `models/paraphrase-multilingual-MiniLM-L12-v2/`
klasöründen çevrimdışı yüklenir. Bu klasörü ilk kez hazırlamak için:

```bash
uv run python scripts/download_model.py
```

## Veri hazırlığı

Ham OCR Excel dosyasından veritabanı oluşturma, embedding indeksi üretme ve
doğrulama araçları `scripts/` altındadır. Bunlar dağıtım paketine dahil edilmez.
Gerçek veri dosyaları Git dışında tutulur.

## Eski / geliştirici Streamlit arayüzü

`app.py` Streamlit arayüzü korunmaktadır; dağıtım paketinin bir parçası değildir.
Geliştirici kullanımı için gerekli ek paketlerle şu komut kullanılabilir:

```bash
uv sync --group dev
uv run streamlit run app.py
```

Uygulama, PostgreSQL'e bağlanamazsa veya `data/symptom_index.npz` bulunamazsa hangi komutu
çalıştırmanız gerektiğini belirten bir hata mesajı gösterip duracaktır.

## Profil bazlı sorgu

Kullanıcı yaşını, cinsiyetini ve semptomunu girer. Sistem semantik olarak
benzer geçmiş semptomları bulur; ardından yalnızca aynı cinsiyette ve geçmiş
ziyaret tarihinde aynı yaş grubunda (15-17, 18-29, 30-44, 45-59, 60+) olan
doğrulanmış kayıtları toplulaştırır. Ekrana hasta adı veya geçmişte yazılmış
ham semptom cümlesi verilmez.

Sonuç tedavi önerisi değildir: yalnızca bu demografik profil ve semptomla
uyumlu geçmiş kayıtlardaki ilaç örüntüsünü, kişi/ziyaret sayısı ile birlikte
gösterir. Örneklem 20 ziyaretten veya 5 kişiden küçükse sonuç açıkça uyarılı
olarak gösterilir.

## Mobil uygulama (Psikord)

Sunucu tarafı `demo_server.py` içinde `/api/m` önekiyle çalışır. İlk kurulumda
demo hesaplarını oluşturun (varsa dokunmaz):

```bash
uv run python scripts/seed_mobile_users.py
```

Demo hesapları: `doktor` / `psikord-doktor`, `hemsire` / `psikord-hemsire`,
`admin` / `psikord-admin` (şifreler `TRSM_SEED_PASSWORD_<ROL>` ile değiştirilebilir).

Telefonun erişebilmesi için sunucuyu yerel ağa açın (yalnızca güvenilir Wi-Fi):

```bash
TRSM_HOST=0.0.0.0 uv run python demo_server.py
```

Mobil uygulama `mobile/` klasöründedir; ayrıntılar `mobile/README.md`.

### Yeni rapor akışı (tür bazlı kayıt)

Mobilde "Yeni rapor" ekranı üç adımdır:

1. **Hasta:** listeden seçilir ya da ad-soyad, doğum tarihi ve cinsiyetle yeni hasta kaydedilir.
   Aynı ad ve doğum tarihiyle hasta varsa uyarı gelir ("Onu seç" / "Yine de yeni ekle").
2. **Sayfalar:** bir formun sayfaları arka arkaya çekilir, her biri telefonda karartılır ve
   sunucuda Qwen ile okunur. Bütün sayfalar tek rapor (tek `belge`) olur.
3. **Tür ve onay:** sistem türü önerir (metindeki `RH.FR.xxx` kodu, yoksa gövde kelimeleri, yoksa
   "Diğer belge"). Doktor türü değiştirebilir, metni düzeltir, rapor tarihini seçer, kimlik
   onayını işaretler ve kaydeder.

Kayıt Excel kurulumuyla aynı tablolara aynı kurallarla, tek işlemde yazılır: `belge`
(`kaynak = 'mobil'`, önerilen ve seçilen tür ayrı), `belge_sayfa`, `ham_satir`, türün tablosu;
RH.FR.005 ve RH.FR.001'de ayrıca `ziyaret`, `ilac_kullanimi`, `semptom_kaydi`. Metin kayıttan önce
sunucuda yeniden temizlenir; hastanın kendi adı metinde geçerse maskelenir. Kimlik yalnız `hasta`
tablosunda durur. Aynı `istek_kimligi` ile ikinci istek yeni belge açmaz.
Hastanın dosyasında raporlar tür başlığıyla ("RH.FR.001 — Bakım Planı – Değerlendirme") listelenir.

Uç noktalar (`/api/m`, doktor ve hemşire):

| Uç nokta | İş |
|---|---|
| `POST /hastalar` | Hasta oluştur (409: aynı hasta var, `hasta_id` döner) |
| `POST /rapor/ocr`, `GET /rapor/ocr/<is_id>` | Sayfa başına OCR (değişmedi) |
| `POST /rapor/tur-onerisi` | Sayfa metinlerinden tür önerisi |
| `POST /raporlar` | Raporu kaydet |
| `GET /hastalar/<id>/belgeler`, `GET /belgeler/<id>` | Hastanın raporları ve bir raporun metni |

Eski `POST /kayit/anonim` kaldırıldı. Yeni semptomlar `build_symptom_index.py` yeniden
çalıştırılana kadar benzerlik aramasına girmez. `run_typed_pipeline.py --overwrite` mobil kayıtları
yeni veritabanına taşır.

> **Gerçek hastayla kullanmadan önce danışman ve etik kurul onayı gerekir.** Bu akışta hasta
> ad-soyad ve doğum tarihiyle sunucuda tutulur.

## Hasta–doktor ataması ve hemşire akışı

Admin her gün randevu listesini CSV/Excel olarak **Randevu** sekmesinden yükler. Eşleşme ad ve varsa doğum tarihiyle yapılır; belirsiz veya çakışan kayıtlar otomatik atanmaz ve admin elle inceleme için uyarılır. Şablonlar `docs/randevu_sablonu.csv` ve `docs/randevu_sablonu.xlsx` içindedir. Doktorun randevu sistemindeki adı **Kullanıcılar** ekranından bir kez kaydedilir.

Doktor yalnız kendisine atanmış hastaları açabilir; hasta dosyasından doktor devri yapabilir. Hemşire hasta listesinde gezinemez: ad-soyad ve doğum tarihiyle tam eşleşme arar veya yeni hasta açar. Yetkisi 8 saat sürer ve çıkışta kapanır. Hemşirenin gönderdiği rapor doktorun gelen kutusuna düşer; yalnız doktor onaylayınca kalıcı belge olur. Hemşire gönderdiği raporun metnini sonradan göremez.

| Rol | Erişim |
|---|---|
| Doktor | Kendi hastaları, gelen raporlar, onay/red ve devir |
| Hemşire | Tam eşleşmeyle hasta bulma, OCR ve doktora rapor gönderme |
| Admin | Randevu listesi, atanmamış hastalar, doktor atama ve oturum kapatma |

Kişi düzeyindeki adsız analizler varsayılan olarak doktorun kendi hastalarıyla sınırlıdır. Eski tüm-kayıt görünümü yalnız `TRSM_KISI_ANALIZI_TUMU=1` ile açılabilir; bu tercih danışmanla kararlaştırılmalıdır.
