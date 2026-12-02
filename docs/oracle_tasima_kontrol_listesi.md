# Oracle'a taşıma kontrol listesi (Google girişi + yeni arka uç)

**Bu belge yalnız listedir.** Taşıma, Betül'ün açık onayıyla ayrı bir adım olarak yapılır (plan Görev 11).
Önkoşul: Google Cloud istemcisi hazır (`docs/google_oauth_kurulum.md`). Sunucu bilgileri: `AGENTS.md`.

## Neden önemli
Oracle'daki kod Ekim 2026 sürümü: tür bazlı şema, hasta-doktor ataması, yeni rapor akışı, gelen kutusu ve Google girişi **yok**.
Mobil uygulamanın yeni ekranları için bütün arka uç taşınmalı. Sunucuda yalnız **sahte veri** var; gerçek hasta verisi taşınmaz.

## 0. Hazırlık (yerelde)
- [ ] Tam test paketi yeşil: `uv run pytest -q` ve `cd mobile && npx jest && npx tsc --noEmit`.
- [ ] Çalışma ağacı temiz: taşınacak commit'ler belli (`git log --oneline`).
- [ ] Sunucudaki sahte veriden kaybedilecek bir şey yok (300 sahte hasta; yeniden üretilebilir, bkz. AGENTS.md §6).

## 1. Yedek (sunucuda)
- [ ] Veritabanı yedeği: `cd ~/trsm && sudo docker compose exec -T db pg_dump -U trsm trsm > ~/yedek_$(date +%Y%m%d_%H%M).sql`
- [ ] Kod yedeği: `cp -r ~/trsm ~/trsm_yedek_$(date +%Y%m%d)` (modeller ve `data/` büyükse yalnız `trsm/`, `demo_server.py`, `scripts/`, `tests/` yeterli).
- [ ] Mevcut ayar dosyalarını not et: `/etc/systemd/system/trsm.service`, `trsm.service.d/*.conf` (içindeki anahtarlar ekrana yazdırılmaz).

## 2. Kod gönderme (yerelden)
- [ ] AGENTS.md §6'daki `rsync` komutu (hasta verisini ve `.env`, `/data/`, `/mobile/`, `/docs/` dosyalarını dışarıda bırakır).
- [ ] `trsm/mobile_api/ocr.py` bu gönderimle **güvenlik sertleştirmeleriyle** güncellenir (https zorunlu, yönlendirme sınırı, yanıt sınırı). `ocr_modal.conf` ayarı korunur.

## 3. Bağımlılıklar ve şema (sunucuda)
- [ ] `cd ~/trsm && ~/.local/bin/uv sync --no-dev` (yeni bağımlılıklar: `google-auth`, `requests`).
- [ ] Servisi yeniden başlat: `sudo systemctl restart trsm`. Açılışta `create_schema` yeni tabloları/sütunları ekler (`kullanici.durum`, `google_oturum`, `hasta_doktor`, …); mevcut kullanıcılar `durum='aktif'` kalır.
- [ ] `curl -s localhost:8765/api/m/saglik` → `{"durum":"ok"}`; `sudo journalctl -u trsm -n 30` içinde hata yok.

## 4. Sahte veri ve hesaplar
- [ ] Sahte veriyi yeni şemaya göre yeniden üretmek gerekiyorsa AGENTS.md §6 betikleri (TRUNCATE + `seed_synthetic_demo.py` + indeks). **Önce betiğin yeni şemayla çalıştığını doğrula** (yerelde `trsm_test` üzerinde).
- [ ] Demo hesapları var mı: `doktor`, `hemsire`, `admin` (`scripts/seed_mobile_users.py`; var olan kullanıcıya dokunmaz).
- [ ] Randevu/atama akışı için sahte randevu dosyası (`docs/randevu_sablonu.csv`) ile deneme.

## 5. Google ayarları
- [ ] `docs/google_oauth_kurulum.md` adım 6: `TRSM_GOOGLE_CLIENT_ID`, `TRSM_GOOGLE_CLIENT_SECRET`, `TRSM_PUBLIC_URL`, `TRSM_GOOGLE_IZINLI_ALAN`, Expo Go demosu için `TRSM_GOOGLE_EXPO_HOSTS` (Mac'in yerel IP'si; boşsa Expo dönüşü reddedilir) (sunucudaki `override.conf`, yalnız root okur). **Sır sohbete yazılmaz.**
- [ ] `sudo systemctl restart trsm`.

## 6. Sunucuda testler
- [ ] `cd ~/trsm && ~/.local/bin/uv run pytest -q` (sunucuda veritabanı `trsm_test` içinde ayrı şemalarla çalışır). Sonuç olduğu gibi raporlanır.

## 7. Uçtan uca doğrulama
- [ ] Mobil `mobile/.env` adresi Funnel adresini gösteriyor (`EXPO_PUBLIC_API_URL=https://trsm-sunucu.tail42dcb3.ts.net`).
- [ ] Demo hesabıyla giriş (doktor, hemşire, admin) çalışıyor; yönetici ekranı açılıyor.
- [ ] Expo Go ile test Gmail'i: **Google ile kayıt** → "Başvurunuz alındı" → admin hesabında "Onay bekleyenler" → **Onayla** (rol seç) → Google ile giriş → ana ekran.
- [ ] **Reddedilen** hesap girişi engelleniyor; **kayıtsız** Gmail "Kayıt bulunamadı" görüyor; **gmail.com dışı** hesap "Yalnızca Gmail hesapları" görüyor.
- [ ] Ayarlar'dan demo hesabına Google bağlama çalışıyor; bağladıktan sonra Google ile giriş aynı hesaba düşüyor.
- [ ] OCR hâlâ Modal'a gidiyor (`motor` alanı `qwen3.5-2b-lora-1280`), sahte sayfayla.

## 8. Geri dönüş planı
- Sorun çıkarsa: `sudo systemctl stop trsm`, `~/trsm_yedek_*` klasörünü geri al, gerekirse `psql` ile yedekten dön, `sudo systemctl start trsm`.
- Yalnız Google sorunuysa: `override.conf` içindeki `TRSM_GOOGLE_*` satırlarını sil, `systemctl restart trsm` (Google uç noktaları 503 `google_kapali` döner, şifreli giriş çalışmaya devam eder).

## 9. Belgeler
- [ ] AGENTS.md (yeni sunucu durumu, ayar dosyaları) ve HANDOFF.md güncellenir.
