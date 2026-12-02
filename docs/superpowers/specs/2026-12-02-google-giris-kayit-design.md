# Google ile giriş/kayıt (yönetici onaylı) ve arayüz tamamlama — tasarım (2.12.2026)

Durum: ONAYLANDI (Betül, 2.12.2026). Sonraki adım: uygulama planı.

## Amaç ve neden
Hoca mobil uygulamada Gmail ile giriş ve kayıt gibi hesap mekanizmalarının ve arayüzün son hâline getirilmesini istedi.
Uygulama hasta verisi tutan klinik bir sistemin istemcisi: herkes Gmail'iyle girip rol seçebilmemeli.
Proje sahibi (Betül) karar verdi: **kişi Google ile kayıt olur, hesap "onay bekliyor" kalır, yönetici onaylayıp rolü verir.**
Demo Expo Go ile yapılacak. İleride canlıya alınabilmesi istenir.

## Hedefler
1. "Google ile giriş" düğmesi çalışır (onaylı hesaplar için).
2. "Google ile kayıt ol": ad soyad + istenen rol (doktor/hemşire) → Google doğrulaması → onay bekleyen hesap.
3. Yönetici Kullanıcılar ekranında bekleyenleri görür; rol vererek onaylar ya da reddeder.
4. Onaysız, reddedilmiş hesap hiçbir veriye erişemez; kullanıcıya durumu açıkça söylenir.
5. Mevcut hesap (kullanıcı adı/şifre) Ayarlar'dan Google hesabı bağlayabilir (ekranda zaten "Yakında" kartı var).
6. Arayüz ve iç ekranlarda eksiklerin giderilmesi (Bölüm 6).

## Hedef olmayanlar / karşı hedefler
- Herkese açık, otomatik rol veren kayıt YOK (hasta verisi için kabul edilemez).
- Şifre ile kayıt/şifre sıfırlama bu işte YOK (yalnız Google ile kayıt). Yönetici açtığı hesaplar şifreyle girmeye devam eder.
- Mağaza yayını, Apple/Google Play kuralları bu işin dışında.
- Gerçek hasta verisini sunucuya taşımak bu işin dışında (ayrı karar).

## Kısıtlar
- Expo Go: yerel Google SDK çalışmaz; tarayıcı tabanlı akış gerekir.
- Google'ın yönlendirme (redirect) adresi herkese açık HTTPS olmalı ve telefonun tarayıcısından erişilebilmeli.
- Google test aşamasında yalnız "test kullanıcıları" listesindeki hesapları (en çok 100) alır; herkese açmak için uygulama doğrulaması ve kendi alan adı gerekir (canlı için).
- Mevcut token (imzalı, süreli) ve oturum sürümü mekanizması korunur; Google yalnızca kimlik doğrulama yolunu ekler.

## Yaklaşımlar (seçilen: B)
- A. Yerel Google SDK (derleme gerekir): en iyi deneyim, Expo Go'da çalışmaz. Elendi (demo Expo Go).
- **B. Tarayıcıda Google girişi, kodu sunucu işler: SEÇİLDİ.** Expo Go ve derlenmiş uygulamada aynı kod. Sunucu Google istemci sırrını tutar.
- C. Telefonda `expo-auth-session` ile jeton: Expo Go'da güvenilmez. Elendi.

## Tasarım (B)

### Akış
1. Uygulama `POST /api/m/google/baslat` çağırır: `{amac: giris|kayit|bagla, geri_donus, ad_soyad?, rol_talebi?}`.
   Sunucu `state` + PKCE doğrulayıcısı üretir, 10 dk geçerli olarak veritabanında saklar, Google yetkilendirme adresini döner.
   (`bagla` için normal Bearer token gerekir.)
2. Uygulama `expo-web-browser` ile adresi açar. Google, kullanıcıyı sunucudaki `GET /api/m/google/geri?code&state` adresine yönlendirir.
3. Sunucu kodu Google'a verir (istemci sırrı + PKCE), kimlik jetonunu doğrular (imza, `iss`, `aud`, süre, `email_verified`).
4. Sonuç:
   - `giris`, bilinen ve **aktif** hesap → tek kullanımlık, 60 sn'lik `kod` üretir.
   - `giris`, hesap yok → sonuç `kayitli_degil`; uygulama kayıt ekranını önerir.
   - `giris`, durum `bekliyor` / `reddedildi` → ilgili sonuç, kod yok.
   - `kayit`, yeni Google kimliği → `durum=bekliyor` hesap oluşturulur (rastgele, kullanılamaz şifre özeti), sonuç `bekliyor`.
   - `bagla` → `google_sub` / `google_eposta` mevcut hesaba yazılır (başka hesapta kayıtlıysa reddedilir).
5. Sunucu uygulamanın geri dönüş bağlantısına yönlendirir (`...?sonuc=...&kod=...`). Expo Go'da bağlantı `exp://`, derlemede özel şema; `Linking.createURL` ile üretilir ve doğrulanır.
6. Uygulama `POST /api/m/google/degistir {kod}` ile kodu bozdurur; yanıt `/giris` ile aynı: `{token, kullanici}`.

### Veri
- `kullanici` tablosuna: `durum` (`aktif` | `bekliyor` | `reddedildi`, varsayılan `aktif`; mevcut hesaplar aktif kalır), `rol_talebi`, `onaylayan_id`, `onay_zamani`.
- Yeni tablo `google_oturum` (state, PKCE, amaç, bilgiler, bitiş; ve tek kullanımlık kod, tüketildi işareti). Süresi dolanlar temizlenir.
- Kayıtta `kullanici_adi` e-postanın yerel kısmından türetilir, çakışırsa sayı eklenir. Ham e-posta `google_eposta`'da tutulur.
- Bekleyen hesabın `rol` sütunu (NOT NULL, kontrol kısıtı) `rol_talebi` ile doldurulur ama `durum != aktif` iken hiçbir yerde yetki vermez.

### Güvenlik
- `requires()` ve token doğrulama `durum == 'aktif'` şartı arar; bekleyen/reddedilen hesabın eski token'ı da çalışmaz.
- `state` tek kullanımlık ve süreli; kod tek kullanımlık, 60 sn; PKCE; yalnız `email_verified` kabul; uygulama geri dönüş adresi izinli şemalara ve `exp://` ile sınırlı.
- Başarısız/şüpheli denemelerde mevcut giriş sınırlayıcısı (`login_limit`) genişletilir; hata mesajları hesabın var olup olmadığını sızdırmaz (giriş denemesinde `kayitli_degil` dışında).
- Tüm onay/ret işlemleri `audit` günlüğüne yazılır; yalnız `admin` yapabilir.
- Google istemci kimliği/sırrı yalnız sunucu ortam değişkenlerinde: `TRSM_GOOGLE_CLIENT_ID`, `TRSM_GOOGLE_CLIENT_SECRET`, `TRSM_PUBLIC_URL`. Mobil pakete girmez.
- Kayıt ve giriş yalnız doğrulanmış `gmail.com` hesaplarına açık (Betül'ün kararı); alan `TRSM_GOOGLE_IZINLI_ALAN` ile ayarlanır (varsayılan `gmail.com`). Kapı ayrıca yönetici onayıdır.

### Yönetici ekranı
Kullanıcılar sekmesinin üstünde "Onay bekleyenler" bölümü: ad, e-posta, istenen rol, zaman; **Onayla (rol seçimi: doktor/hemşire/admin)** ve **Reddet**. Rozet sayısı sekmede görünür. Onaylayan yönetici ve zaman kaydedilir.

### Mobil ekranlar
- Giriş: "Google ile giriş" etkin; altında "Hesabın yok mu? Google ile kayıt ol".
- Kayıt: ad soyad, rol (doktor/hemşire), "Google ile devam et"; sonrası "Başvurun alındı, yönetici onayı bekleniyor" ekranı.
- Giriş sonuçları için net mesajlar: onay bekliyor, reddedildi, kayıtlı değil, iptal edildi.
- Ayarlar: "Google hesabı bağla" etkin, bağlı e-postayı gösterir.

## Bölüm 6 — Arayüz tamamlama
Hocanın hangi yerleri eksik bulduğu bilinmiyor. Yöntem: her ekranı kodda ve (varsa) çalıştırarak gözden geçir, eksikleri listele
(boş/yükleniyor/hata durumları, erişilebilirlik, tutarsızlık, bağlı olmayan düğmeler, "yakında" yazanlar), Betül öncelik verir.
Bu liste ayrı bir ek olarak sunulur; Google işiyle paralel hazırlanır, uygulama onay sonrası yapılır.

## Kararlar (Betül, 2.12.2026)
1. Demo sunucusu **Oracle** (yalnız sahte veri). Yerel sunucu (gerçek hasta verili `trsm_v2`) internete açılmaz.
2. Geliştirme yerelde yapılır; Oracle'a **tek seferde, planlı taşıma** Google kodu hazır olunca ve Google testinden önce yapılır
   (şema güncellemesi, sahte verinin yeni tablolara yeniden üretimi, testler, mobil adres). Sonraki küçük değişiklikler AGENTS.md'deki `rsync` ile gider.
3. Kayıt/giriş yalnız `gmail.com`.
4. Google Cloud projesini Betül kendi hesabında açar (OAuth onay ekranı, web istemcisi, test kullanıcıları); adımlar planda yazılır.

## Builder'a bırakılanlar
Tablo/sütun adları ayrıntısı, sınır sayıları, hata metinlerinin Türkçesi, mevcut testlere uyum, `create_schema` göçü.
