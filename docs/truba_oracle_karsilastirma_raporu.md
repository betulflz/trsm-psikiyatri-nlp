 # TRSM / Psikord — Qwen çıkarımı için TRUBA ve Oracle Cloud karşılaştırması

Tarih: 25.11.2026 · Hazırlayan: Betül Filiz · Durum: ilk deneme sonuçları (yalnızca sahte veri)

## 1. Neden bu çalışma yapıldı?

Projede Qwen3.5 9B dil modeli iki iş için kullanılıyor: (1) semptom benzerliği sorgusunun açıklama notu, (2) mobil uygulamadan çekilen rapor fotoğrafının okunması (OCR). Model, geliştirme bilgisayarlarına sığmadığı için daha önce **Oracle Cloud Always Free** üzerinde bir ARM sunucuda çalıştırıldı. Bu sunucuda GPU yok ve model çok yavaş çalışıyor. Danışmanımızın önerisiyle TÜBİTAK ULAKBİM **TRUBA** kümesindeki GPU'lu kaynaklar denendi.

## 2. Ölçülen sonuçlar

| Ölçüt | Oracle Cloud (mevcut) | TRUBA (deneme) |
|---|---|---|
| İşlemci / hızlandırıcı | 2 OCPU ARM CPU, 12 GB RAM, **GPU yok** | `akya-cuda` kuyruğu, **NVIDIA Tesla V100 16 GB** (sunucuda 4 GPU, işe 1 GPU verildi) |
| Qwen3.5 9B üretim hızı | **~2,9 token/sn** | **51,2** (ilk istek) ve **64,5 token/sn** (model bellekteyken) |
| Modelin ilk yüklenmesi | ~37 sn | 10,6 sn |
| Fark | — | Yaklaşık **22 kat daha hızlı** (64,5 / 2,9) |
| Qwen açıklama notu | 1–2 dk (soğukta +37 sn) | Henüz ölçülmedi; hız farkına göre çok daha kısa beklenir |
| OCR, bir rapor sayfası | 6,5–10,5 dk | **Henüz ölçülmedi** |
| Kullanılabilirlik | 7/24 açık | Sıraya girilen iş; denemede 6 dk kuyruk bekledi |
| Ücret | Ücretsiz (Always Free) | Hoca hesabı üzerinden, akademik kaynak |

Not: Hız ölçümü sahte bir Türkçe cümleyle yapıldı. OCR hızı için görüntü kodlayıcının GPU'daki süresi ayrıca ölçülmeli. Oracle'daki OCR süresinin yaklaşık %75'i görüntü kodlayıcıdan geliyordu, GPU'nun burada büyük fark yaratması beklenir ama bu sayı henüz doğrulanmadı.

## 3. İki sistemin yapısal farkı

| Konu | Oracle Cloud | TRUBA |
|---|---|---|
| Çalışma biçimi | Normal sunucu: her zaman açık, servis olarak çalışır | **Toplu iş (batch)**: Slurm kuyruğuna iş gönderilir, sırası gelince çalışır, süre dolunca kapanır |
| Süre sınırı | Yok | `akya-cuda` ve `barbun-cuda` en fazla **3 gün**; `debug` kuyruğu 4 saat |
| Erişim | Herkese açık HTTPS adresi (Tailscale Funnel), telefondan doğrudan | **VPN zorunlu** (OpenVPN), sonra SSH. İnternetten doğrudan erişilemez |
| Depolama | 100 GB disk, kalıcı | `/arf/scratch` **30 gün sonra otomatik silinir**, yedekleme yok; kota 2 TB ve 500 bin dosya |
| Donanım paylaşımı | Tek kullanıcı | Ortak küme: aynı sunucudaki diğer GPU'lar başkalarının işleriyle dolu |
| İnternet erişimi | Var | GPU node'unda var (test edildi), model doğrudan indirilebildi |
| Veritabanı, web, mobil API | Burada çalışıyor | Burada çalıştırılamaz (sürekli açık servis uygun değil) |

## 4. Gizlilik (KVKK)

- İki ortamda da yalnızca **sahte veriyle** çalışıldı. Gerçek hasta verisi hiçbir ortama taşınmadı.
- TRUBA ortak bir araştırma kümesi. Gerçek hasta verisi (ya da gerçek hasta fotoğrafı) bu ortamda işlenecekse etik kurul ve danışman onayı ile TRUBA'nın kişisel veri politikasının sorulması gerekir.
- Önerilen yapıda veritabanı TRUBA'ya hiç gitmez. TRUBA yalnızca metin ya da (telefonda karartılmış) görüntü alıp cevap döndürür. Yine de bu bile kişisel veri işlenmesi sayılabileceği için onay gerektirir.

## 5. Önerilen mimari (henüz denenmedi)

TRUBA, Oracle'ın **yerine** geçmez, onu **tamamlar**:

- **Oracle (7/24):** Flask API, PostgreSQL, web sayfası, herkese açık adres, mobil uygulama bağlantısı.
- **TRUBA (GPU):** yalnız Qwen çıkarımı. Ollama, bir Slurm işi olarak çalışır. Oracle ya da yerel sunucu, SSH tüneliyle (VPN gerekir) bu Ollama'ya bağlanır. Projenin kodu uzaktaki Ollama'yı zaten destekliyor (`OLLAMA_HOST` ortam değişkeni), kod değişikliği gerekmiyor.

Bu mimarinin açık soruları:
1. **VPN ve tünel:** Oracle sunucusunun TRUBA VPN'ine bağlanabilmesi (ya da tünelin başka bir bilgisayardan kurulması) gerekir. Sürekli çalışan bir otomasyon için TRUBA'nın izni ve uygun bir yöntem gerekir.
2. **Sürekli servis:** TRUBA işlerinin süre sınırı olduğu için servis işi periyodik olarak yeniden gönderilmeli. Kuyrukta bekleme süresi tahmin edilemez.
3. **Politika:** TRUBA'da dışarıdan istek alan bir servis çalıştırmanın kullanım politikasına uygun olup olmadığı TRUBA destek ekibine (grid-teknik@ulakbim.gov.tr) sorulmalı.

## 6. Dürüst değerlendirme

**TRUBA'nın kattığı:** Hız. Üretim hızı yaklaşık 22 kat arttı. Bu, açıklama notlarının "bekleme" değil "anında" olmasını sağlar ve OCR'ı pratik hale getirebilir.

**TRUBA'nın getirdiği kısıtlar:** Sürekli açık olmayan, VPN'e bağlı, kuyruğa tabi, dosyaları silinen bir ortam. Doktorların her an kullanacağı canlı bir sistem için tek başına yetmez.

**Bu yüzden:** Canlı demo için en uygun seçenek, Oracle'ı ana sistem olarak tutup hız gerektiğinde TRUBA'yı GPU motoru olarak kullanmak. Toplu işler için (arşiv taraması, semptom etiketleme) TRUBA doğrudan, tüneli beklemeden kullanılabilir.

## 7. Sıradaki adımlar

1. Sahte bir rapor sayfasıyla **OCR süresini** TRUBA'da ölçmek.
2. Ollama'yı açık tutan bir iş göndermek ve **SSH tüneliyle** yerel projeyi bağlayıp uçtan uca denemek.
3. TRUBA destek ekibine servis çalıştırma politikasını sormak.
4. Gerçek veri kararını (etik kurul, danışman) netleştirmek. Bu karar verilmeden gerçek veri hiçbir ortamda kullanılmayacak.
5. Sonuçlara göre mimariye karar vermek (yalnız Oracle, Oracle + TRUBA GPU, ya da toplu işlerde TRUBA).

## 8. Kaynaklar

- TRUBA kullanıcı dokümanları: https://docs.truba.gov.tr/ (kuyruk bilgisi, GPU kılavuzu, depolama, OpenVPN ve SSH bağlantısı)
- Denemenin adım adım kaydı: `docs/truba_deneme_rehberi.md`
