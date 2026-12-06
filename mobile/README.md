# Psikord (mobil)

TRSM arşivindeki hasta dosyalarını doktor ve hemşire için gösteren Expo uygulaması.

## Çalıştırma

1. Bilgisayarda sunucuyu yerel ağa açın (repo kökünde):
   `uv run python scripts/seed_mobile_users.py` ve `TRSM_HOST=0.0.0.0 uv run python demo_server.py`
2. Bilgisayarın yerel IP'sini bulun (macOS: `ipconfig getifaddr en0`).
3. `cp .env.example .env` ve `EXPO_PUBLIC_API_URL`'i `http://<IP>:8765` yapın.
4. `npm install` ve `npx expo start`; telefonda Expo Go ile QR kodu okutun.
   Telefon ve bilgisayar aynı Wi-Fi'da olmalı.

Adres değişirse uygulamada Ayarlar → Sunucu satırından güncelleyebilirsiniz.

Demo hesapları: `doktor` / `psikord-doktor`, `hemsire` / `psikord-hemsire`, `admin` / `psikord-admin`.

## Test

`npm test`

## Fotoğraftan rapor okuma (Qwen OCR)

Yeni dosya → Rapor sayfaları bölümünde kameradan veya galeriden fotoğraf
eklenince `/api/m/rapor/ocr` adresine yüklenir. Sunucu fotoğrafı bir okuma
kuyruğuna alır ve iş numarası döner (202). Uygulama 5 saniyede bir
`/api/m/rapor/ocr/<is_id>` adresini sorar, beklerken sırayı ve geçen süreyi gösterir.

Okumayı Ollama'daki görsel destekli model yapar: varsayılan `TRSM_LLM_MODEL`
(sunucuda `qwen3.5:9b`), istenirse `TRSM_OCR_MODEL` ile ayrı seçilir. CPU
sunucusunda bir sayfa birkaç dakika sürer; aynı anda tek sayfa okunur, en fazla
10 iş sırada bekler. `TRSM_LLM_THINK=false` önerilir.

Sunucu en fazla 12 MB / 25 megapiksel görsel kabul eder ve uzun kenarı 1280
piksele indirir. Fotoğraf yalnızca bellekte tutulur, okunduktan sonra bırakılır;
diske ve veri tabanına yazılmaz. Okunan metin bir saat sonra bellekten silinir.
Taslağı kaydet fotoğrafları ve metinleri cihazda saklar.

## Kimliksiz kayıt akışı (KVKK)

1. **Karartma (telefonda):** Seçilen her fotoğraf önce karartma ekranında açılır. Doktor ad, TC, adres ve telefonun üzerine parmakla kutu çizer. Sunucuya yalnızca karartılmış kopya gider (`react-native-view-shot`).
2. **Otomatik temizlik (sunucuda):** Qwen'in okuduğu metinden etiketli kimlik alanları, TC, telefon, e-posta ve hitaplı isimler silinir (`trsm/deidentification.py`). Ham çıktı saklanmaz.
3. **Doktor onayı:** Metin düzenlenebilir. "Kimlik bilgisi kalmadı" kutusu işaretlenmeden gönderilemez.
4. **Anonim kayıt:** `POST /api/m/kayit/anonim` yalnızca yaş, cinsiyet ve metinleri alır. Hasta `ANON-…` koduyla yazılır; kodun kime ait olduğunu sunucu bilmez. Metin kayıttan önce yeniden temizlenir.

Ad, soyad, TC ve doğum tarihi yalnızca cihazdaki taslakta kalır. Yeni kayıtların semptom aramasına girmesi için sunucuda `scripts/build_symptom_index.py` yeniden çalıştırılmalıdır.

## Sorun giderme

- **"Sunucuya ulaşılamıyor"**: Telefon ve bilgisayar aynı Wi-Fi'da mı? Sunucu
  `TRSM_HOST=0.0.0.0` ile mi açıldı? macOS güvenlik duvarı Python'a gelen
  bağlantılara izin veriyor mu? Ayarlar → Sunucu adresinden IP'yi güncelleyin
  (adres değişince güvenlik için oturum kapanır, yeniden giriş gerekir).
- **Port 5000 kullanmayın**: macOS'ta AirPlay Receiver tarafından işgal edilir;
  varsayılan 8765'tir.
- **Oturum aniden kapandı**: Token 12 saat geçerlidir; sunucunun
  `data/mobile_secret.key` dosyası değişirse tüm oturumlar düşer.
- **`demo_server.py` başlangıçta "too many SQL variables" veriyor**: Eski demo
  sayfasının kategori hesabı bazı SQLite sürümlerinde takılır. Mobil API bu
  hesaba bağlı değildir; sunucuyu doğrudan çalıştırın:
  `uv run python -c "import demo_server as d; d.app.run(host='0.0.0.0', port=8765)"`
- **Ağa açıkken eski demo**: `TRSM_HOST=0.0.0.0` iken eski kimliksiz uç noktalar
  (`demo.html` dahil) yalnızca sunucunun çalıştığı bilgisayardan erişilebilir;
  ağdaki cihazlar sadece `/api/m` kullanır.
- **Google ile giriş ve kayıt**: Tarayıcı tabanlı akıştır, Expo Go'da çalışır
  (telefonda uçtan uca denendi). Sunucuda Google istemci kimliği/sırrı ve
  `TRSM_PUBLIC_URL` ayarlı olmalıdır; yalnız doğrulanmış gmail.com hesapları kabul
  edilir. Kayıt "onay bekliyor" olarak başlar; yönetici onaylayınca giriş açılır.
  Google proje durumu: test modu (test kullanıcıları dışındakiler giremez).
- **Hesap yönetimi**: Her kullanıcı Ayarlar'dan şifresini değiştirebilir. "Şifremi
  unuttum" e-postayla değil yönetici üzerinden çözülür: Kullanıcılar ekranında
  yönetici geçici şifre belirler. Yönetici ayrıca rol değiştirebilir, hesabı
  kapatıp açabilir ve reddedilen başvuruyu beklemeye geri alabilir (kendi
  hesabında bu eylemler kapalıdır).
