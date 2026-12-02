# Google ile giriş: Google Cloud kurulumu (Betül için adım adım)

Amaç: uygulamadaki "Google ile giriş/kayıt" düğmelerinin çalışması için Google'da bir **OAuth istemcisi** oluşturmak.
Bunu **senin Google hesabında** yapıyorsun; ben senin hesabına giremem. Bitince iki değer (istemci kimliği, istemci sırrı) çıkacak.
**İstemci sırrını kimseyle ve sohbetle paylaşma, repoya yazma.** Yalnız sunucudaki ayar dosyasına gidecek.

> Google'ın menü adları zaman zaman değişir (şu an "Google Auth Platform" altında "Marka / Kitle / İstemciler" sekmeleri görünür).
> Adlar farklıysa aynı işi yapan sekmeyi arayın. Takıldığın ekranın görüntüsünü gönder (sır içermeyen kısmını).

## Önceden bilmen gerekenler
- Demo sunucusu Oracle'daki adres: `https://trsm-sunucu.tail42dcb3.ts.net`. Google'ın geri döneceği adres tam olarak
  `https://trsm-sunucu.tail42dcb3.ts.net/api/m/google/geri` olacak.
- Uygulama yalnız **doğrulanmış gmail.com** hesaplarını kabul eder (sunucu ayarı `TRSM_GOOGLE_IZINLI_ALAN`, varsayılan `gmail.com`).
- Başta uygulama Google'da **"Test" durumunda** kalır: yalnız senin "test kullanıcıları" listesine eklediğin Gmail adresleri girebilir (en çok 100).

## Adımlar
1. https://console.cloud.google.com adresine kendi Gmail hesabınla gir.
2. Üstteki proje seçiciden **Yeni proje** aç. Ad: `psikord-demo`. Oluştur ve projeyi seç.
3. **Google Auth Platform** (ya da "API'ler ve Hizmetler" → "OAuth izin ekranı") bölümüne git ve **Başla**'ya bas.
   - Uygulama adı: `Psikord`. Kullanıcı destek e-postası: kendi Gmail adresin.
   - Kitle: **Harici** (External).
   - İletişim e-postası: kendi adresin. Koşulları kabul et, oluştur.
4. **Kitle** (Audience) sekmesinde yayın durumunun **Test** olduğunu gör. **Test kullanıcıları** bölümüne, uygulamaya girmesini istediğin
   Gmail adreslerini ekle: kendi adresin, hocanın göstereceğin hesap, deneme hesapları. (Listede olmayan hesap "erişim engellendi" görür.)
5. **İstemciler** (Clients) sekmesinde **İstemci oluştur**:
   - Uygulama türü: **Web uygulaması** (Android/iOS değil; akış sunucudan yürüyor).
   - Ad: `psikord-sunucu`.
   - **Yetkili yönlendirme URI'leri** (Authorized redirect URIs) → **URI ekle**:
     `https://trsm-sunucu.tail42dcb3.ts.net/api/m/google/geri`
     (Adresi birebir yaz: sonda `/` yok, `https`, büyük/küçük harf aynı.)
   - Oluştur. Açılan pencerede **İstemci kimliği** (`...apps.googleusercontent.com`) ve **İstemci sırrı** görünür. İkisini güvenli bir yere kopyala.
6. Bana yalnız **"istemci hazır"** de. Kimliği ve sırrı sunucuya ben yazarım, ama bunu **sana sorarak** yaparım; sırrı sohbete yazmak yerine
   şu komutla sen de koyabilirsin (sunucuda, sırrı ekrana yazmadan):
   ```bash
   ssh -i ~/.ssh/trsm-oracle.key ubuntu@92.5.151.72
   sudo systemctl edit trsm     # açılan dosyaya aşağıdaki satırları yaz, kaydet
   [Service]
   Environment=TRSM_GOOGLE_CLIENT_ID=<istemci kimliği>
   Environment=TRSM_GOOGLE_CLIENT_SECRET=<istemci sırrı>
   Environment=TRSM_PUBLIC_URL=https://trsm-sunucu.tail42dcb3.ts.net
   Environment=TRSM_GOOGLE_IZINLI_ALAN=gmail.com
   Environment=TRSM_GOOGLE_EXPO_HOSTS=<Expo Go demosu için Mac'inin yerel IP'si, ör. 192.168.1.20>
   sudo systemctl restart trsm
   ```
   (`systemctl edit` dosyası yalnız root tarafından okunur; ayrıca `sudo chmod 600` gerekmez ama `/etc/systemd/system/trsm.service.d/` altında
   `override.conf` olarak kaydolur.)

### Expo Go ile demo: `TRSM_GOOGLE_EXPO_HOSTS` (güvenlik ayarı)
Expo Go'da Google'dan dönüş adresi `exp://<Mac'inin yerel IP'si>:8081/--/google` olur. Sunucu, giriş kodunu başka bir sunucuya
götürebilecek bir adrese yönlendirmemek için **Expo adreslerini varsayılan olarak reddeder**; yalnız `TRSM_GOOGLE_EXPO_HOSTS` içine
birebir yazdığın sunucuları kabul eder (virgülle birden çok). Derlenmiş uygulamada (`psikord://google`) bu ayar gerekmez.
- IP'yi `npx expo start` çıktısındaki `exp://192.168.…:8081` adresinden oku (yalnız IP kısmını yaz, port ve yol yok).
- Ağ değişirse (başka Wi‑Fi) IP değişir; ayarı güncelleyip `sudo systemctl restart trsm` yap.
- `*.exp.direct` tünel adreslerini bilerek varsayılan kabul etmiyoruz (herkes kendi tünelini açabilir). Tünel kullanacaksan tam adresini listeye yaz.

## Doğrulama
- `https://trsm-sunucu.tail42dcb3.ts.net/api/m/google/geri` adresine tarayıcıdan girince "Bağlantı geçersiz ya da süresi doldu" gibi
  sade bir metin görmelisin (Google kapalıysa "Google ile giriş kapalı."). Bu, uç noktanın internetten erişilebildiğini gösterir.
- Uygulamada kayıt dene: Google'da hesap seç → uygulamaya dön → "Başvurunuz alındı". Yönetici ekranında bekleyen hesap görünür.

## Olası sorunlar
- **"redirect_uri_mismatch"**: Google'a girilen adres ile sunucudaki `TRSM_PUBLIC_URL` + `/api/m/google/geri` birebir aynı olmalı.
- **"Erişim engellendi / uygulama doğrulanmadı"**: giren Gmail adresi test kullanıcıları listesinde değil, ya da uygulama test dışında yayınlanmış.
- **Google `ts.net` adresini kabul etmeyebilir.** Test durumunda çalışmasını bekliyorum ama **doğrulanmadı**; ilk denemede görürüz. Kabul
  etmezse ya da canlıya (herkese açık yayın) geçilecekse Google **kendi alan adını** ister (Funnel adresi senin değil). O zaman bir alan adı
  alıp sunucuya bağlamamız gerekir; bu ayrı bir iştir.
- **Herkese açık yayın** (test kullanıcısı sınırını kaldırmak) için Google'ın uygulama doğrulama sürecinden geçmek gerekir (gizlilik politikası
  sayfası, alan adı doğrulaması). Bu demo için gerekmez.
