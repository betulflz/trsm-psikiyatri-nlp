# Devam promptu — 3.12.2026 (Google girişi canlıda, arayüz yenilendi; kalan işler)

Önce `CLAUDE.md`, `AGENTS.md` ve `HANDOFF.md`'nin SON bölümlerini ("3.12.2026" ve "Oracle'a yeni arka uç + Google girişi taşındı") oku.
Kullanıcıyla Türkçe, kısa ve net konuş; teknik terimleri "mala anlatır gibi" açıkla (Betül bunu açıkça istedi). Önce ne yapılacağını anlat, sonra yap.

GİZLİLİK (değişmedi): gerçek hasta verisi (`*.db`, `data/symptom_index.npz`, `spikes/**/cikti/`, `~/trsm_toplu_ocr/`, `~/trsm_kaggle_paket/`, hasta PDF'leri)
okunmaz/yazdırılmaz; yalnız sayılar. Sır dosyalarının İÇERİĞİNİ okuma/yazdırma: `~/.psikord_google_istemci.json`, `~/.trsm_ocr_anahtar`,
sunucudaki `/etc/systemd/system/trsm.service.d/{google,ocr_modal}.conf`. Ekran görüntülerinde sır görünürse kullanıcıyı uyar.

## Şu anki durum (özet)

- **Dal `mobil-uygulama`, commit'ler yerel; push/merge YAPILMADI** (main'e birleştirme kullanıcının kararı). Son commit `87fa6e3`. Testler: Python 707, mobil 207 (`uv run pytest -q`, `cd mobile && npx jest && npx tsc --noEmit`).
- **Google ile giriş/kayıt (yönetici onaylı) yapıldı ve Oracle'da canlı.** Kayıt → "onay bekliyor" → admin onaylar → Google ile giriş. Yalnız doğrulanmış gmail.com. Telefonda (Expo Go, LTE) uçtan uca doğrulandı.
  Tasarım/plan: `docs/superpowers/specs|plans/2026-12-02-google-giris-kayit*.md`. Defter (git dışı, ertelenen minörler orada): `.superpowers/sdd/2026-12-02-google-giris-kayit/progress.md`.
- **Oracle'a bütün yeni arka uç taşındı** (yedekler sunucuda `~/yedekler/`). Ayarlar: `google.conf` (istemci kimliği/sırrı, `TRSM_GOOGLE_EXPO_HOSTS=172.20.10.4` = Mac'in yerel IP'si, **Wi‑Fi değişince değişir**, güncelle + `systemctl restart trsm`).
  Google Cloud projesi `psikord-demo` Betül'ün hesabında, TEST modunda (3 test kullanıcısı).
- **OCR Modal'da:** `trsm-ocr-2b` (damıtılmış Qwen3.5‑2B LoRA, L4 GPU) kullanılıyor; soğuk ilk sayfa ~2–5 dk, sıcak ~8–20 sn. Eski `trsm-ocr` (9B) yayında ama kullanılmıyor (durdurulabilir: `modal app stop trsm-ocr`). Anahtar Modal secret `trsm-ocr-anahtar`.
- **Arayüz yenilendi:** Gelen kutusu, Gönderilenler, Rapor (bekleyen rapor) ve Randevu ekranları ortak bileşenlerle yeniden yazıldı; `FormField` erişilebilirlik etiketi; hemşire "Yeni" sekmesi hatası giderildi (`rolesForTab`). Kullanıcı telefonda "hepsi çalıştı" dedi.
- `mobile/.env` artık Oracle adresini gösteriyor (`https://trsm-sunucu.tail42dcb3.ts.net`); eski yerel adres `mobile/yerel-api-adresi.local`'da. Metro'yu `npx expo start -c` ile başlat.
- Demo hesapları: `doktor`/`psikord-doktor`, `hemsire`/`psikord-hemsire`, `admin`/`psikord-admin`. Betül'ün Gmail'i hemşire olarak onaylı.

## Kalan işler (öneri sırası; her adımda kullanıcıdan onay al)

**1. Arayüz listesinden kalanlar** (`docs/arayuz_eksik_listesi.md`; önceliği Betül'e sor)
   - Şifre değiştirme / şifremi unuttum yok (madde 6).
   - Yönetici ekranı: rol değiştirme, reddi geri alma ("beklemeye geri al"), hesabı kapatma yok (madde 7).
   - Android klavye: `giris.tsx` `KeyboardAvoidingView` Android'de `behavior` almıyor (madde 9).
   - `DoktorDegistir`: yükleniyor/hata/boş durumu ve seçici yok (madde 5). Yeni hasta taslaklarını sunucuya yeniden gönderme yok (madde 17).
   - Erişilebilirlik etiketleri çoğu ekranda eksik (madde 13); koyu/açık tema kontrastı ve büyük yazı ölçülmedi (madde 15).
   - Rapor ekranı küçük cilalar: son kartın altında ~96 px gereksiz boşluk (sekme çubuğu payı), OCR metin sonundaki boş satırlar (sunucuda kırpılabilir; doğrulanmadı).
   - `mobile/README.md` Google satırı eski ("Aşama 2, Expo Go ile çalışmaz").
   - `PillTabBar` kullanıcı rozeti için ayrı test yok.

**2. Demo verisi**
   - Demo `doktor` hesabı hasta görmüyor: yeni kuralla doktor yalnız kendine atanmış hastaları görür, 301 sahte hasta atanmamış. Karar: sahte hastaları demo doktora ata (SQL, geri alınabilir) ya da admin ataması/randevu dosyasıyla.
   - **XLSX randevu yüklemesi sunucuda çalışmayabilir:** `openpyxl` `pyproject.toml`'da dev grubunda, servis `uv run --no-dev` ile çalışıyor. Doğrula; gerekirse bağımlılığı çalışma zamanına taşı (sonra `uv sync`, restart, test).

**3. OCR doğruluğu** — plan hazır, UYGULANMADI: `docs/dogruluk_plani_2026-12-02.md`. Betül'ün kararları bekleniyor: hedef ölçü (genel kelime / klinik alanlar), kaç sayfa düzeltebileceği (öneri 300), Modal kredisinden ne kadar ayrılabileceği. Şu an 2B kelime hatası %47,5 (9B %43,0); hedef %65 doğruluk (~%35 hata). Kaggle/Modal kredisi ve kotayı kontrol et.

**4. Ertelenen güvenlik/dayanıklılık minörleri** (defterde): eşzamanlı aynı-Google kayıtta 500 sayfası, kayıt/bağlama iz kaydının ayrı işlemde olması, Google kod değişimi sırasında açık DB işlemi, `psikord://` şemasının Android'de ele geçirilebilmesi (canlıda https App Links), `cut_repetition` meşru tekrarları kesebilir, Gmail yerel kısmından kullanıcı adı yer kapma.

**5. Canlıya (herkese açık) geçiş öncesi** (karar gerektirir; şimdi gerekmiyor): Google uygulama doğrulaması + kendi alan adı (Funnel `ts.net` adresi senin değil), Apple/Google Play kuralları, gerçek veri için danışman/etik onayı, Flask geliştirme sunucusu yerine gunicorn/waitress, demo şifreleri.

**6. Belgeler:** `docs/proje_okuma_rehberi.md` ve `docs/danisman_mini_sunum.md` hâlâ SQLite diyor; hocaya göstermek için Google girişi + yeni rapor akışını anlatan kısa bir belge/özet hazırlanabilir.

## Bilinen tuzaklar

- Sunucuya yalnız hasta verisi dışındaki kod gider: AGENTS.md §6 `rsync` (ek olarak `.vscode/`, `.worktrees/`, `.superpowers/`, `.claude/` hariç). `rsync` silme yapmaz; sunucuda kalan eski dosyalar olabilir (ör. kullanılmayan `trsm/mobile_api/anonymous_record.py`).
- Sunucuda testi arka planda başlatırken `ssh -n` kullan ve çıktıyı dosyaya yönlendir; yoksa komut takılır. macOS'ta `timeout` komutu yok.
- SSH anahtarı parolalı: kullanıcı `ssh-add --apple-use-keychain ~/.ssh/trsm-oracle.key` yapmadan SSH çalışmaz.
- Yerelde tam test paketi `docker compose up -d` ister; paralel başka pytest çalıştırma (aynı `trsm_test` veritabanı, rastgele hata verir).
- Modal'da boştayken ücret çıkmaz; GPU 120 sn boşta kalınca kapanır. Demodan önce bir sayfa okutarak ısıt. Aylık kredi $30, kullanım limiti $30.
- Sunucuda kalıcı değişiklik yaparsan (servis, ayar, port) AGENTS.md ve HANDOFF.md'yi güncelle.
- Commit'lerde yalnız yaptığın işe ait dosyaları ekle (`git add <dosya>`); çalışma ağacında başka işlerden commit'siz dosyalar var (`spikes/modal_ocr/` içindeki Modal betikleri dahil, `scripts/truba/`, bazı `docs/`). Bunları kullanıcıya sormadan commit etme.

## Hızlı başlangıç

```bash
cd ~/TRSM_Bitirme && git status --short | head
docker compose up -d && uv run pytest -q                     # Python (≈2 dk, 707 geçmeli)
cd mobile && npx jest && npx tsc --noEmit                    # mobil (207 geçmeli)
cd mobile && npx expo start -c                               # Expo Go; telefon ve Mac aynı ağda ya da --tunnel
ssh -i ~/.ssh/trsm-oracle.key ubuntu@92.5.151.72 'systemctl is-active trsm ollama docker; curl -s localhost:8765/api/m/saglik'
```
