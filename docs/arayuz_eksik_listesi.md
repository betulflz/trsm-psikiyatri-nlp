# Mobil arayüz eksik listesi (2.12.2026)

Yöntem: `mobile/app/**` ve `mobile/src/features/**` kodda tek tek incelendi. **Uygulama çalıştırılmadı** (Expo Go ve telefon denemesi yok);
görünüm, kontrast ve klavye bulguları kodu okuyarak çıkarıldı, her biri "kodda görüldü" olarak işaretlidir. Bu belge yalnız denetimdir:
düzeltmeler Betül'ün önceliğinden sonra yapılacak.

Önem: **Y**üksek (kullanıcı takılır ya da yanlış bilgi görür) · **O**rta · **D**üşük.

## 1. Tema ve görünüm tutarsızlığı

> **3.12.2026 YAPILDI:** 1, 2, 3 ve 4. maddeler (Gelen kutusu, Gönderilenler, Bekleyen rapor, Randevu) ortak bileşenlerle yeniden yazıldı: yükleniyor/hata/boş durumları, çekip yenileme, kartlar, geri düğmesi, sabit alt eylem çubuğu, işaret kutusu, reddetme hatası. 12. madde (`FormField` etiketi) ve 16. madde (çekip yenileme) de giderildi. Telefonda görsel olarak doğrulanması bekliyor.

Özet, Dosyalar, Dosya detayı, Kullanıcılar, Sistem, Ayarlar, Giriş ve yeni Kayıt ekranları ortak bileşenleri (`Screen`, `Card`, `Skeleton`, `ErrorState`, `Text` varyantları) kullanıyor.
Aşağıdaki ekranlar kullanmıyor; düz `Text`/`Pressable`/`TextInput` ile yazılmış, temaya (açık/koyu) bağlı değil.

| # | Ekran | Bulgu | Önem |
|---|---|---|---|
| 1 | Gelen kutusu (`GelenKutusuEkrani`) | Stilsiz liste; satırlar kart değil, dokunma geri bildirimi yok; yükleniyor yalnız düz "Yükleniyor…" metni, Skeleton yok; **hata durumu işlenmiyor** (`isError` bakılmıyor): sunucu hatasında "Bekleyen rapor yok." yazar, boş liste ile hata ayırt edilemez; çekip yenileme yok | Y |
| 2 | Gönderilenler (`GonderilenlerEkrani`) | Aynı sorunlar; durum yalnız metin (renkli etiket yok), zaman damgası ham ISO metni olarak gösteriliyor | Y |
| 3 | Bekleyen rapor (`BekleyenRaporEkrani`) | Çıplak `TextInput`'lar (form kodu, sayfa metinleri) tema dışı; yükleme hatası `.catch(() => setItem(null))` ile yutuluyor, ekran "yükleniyor veya bulunamadı" der (ayırt edilemez); **Reddet** isteği hata yakalamıyor (başarısızsa kullanıcı bilgilendirilmez); tarih elle "YYYY-AA-GG" yazılıyor, tarih seçici yok (yeni hasta akışında `DateField` var); "Kimlik bilgisi kalmadığını onayla" düğmesi onay kutusu gibi davranıyor ama işaret kutusu değil | Y |
| 4 | Randevu (`RandevuEkrani`, `Atanmamislar`) | `Screen`/`Card` yok; özet satırları düz metin; atanmamış hasta listesi kendiliğinden yüklenmez ("yenile" basmak gerekir); her hasta için doktor sayısı kadar "… ata" düğmesi (çok doktorda uzun liste, seçici yok); yükleme/boş/hata durumu yok; `any` tipleri; atama sonrası onay mesajı yok | Y |
| 5 | Dosya detayında doktor değiştirme (`DoktorDegistir`) | Onay sorusu ve başarı bildirimi var; ama doktor listesi için yükleniyor/boş/hata durumu yok (liste yüklenemezse hiçbir şey görünmez) ve her doktor ayrı bir düğme (seçici yok) | O |

## 2. Hesap ve giriş akışı

> 3.12.2026 telefonda bulundu ve düzeltildi: hemşirenin "Yeni" sekmesi "Erişim yok" veriyordu (ekran kapısı yalnız doktora açıktı). Kapılar artık sekme listesinden türetiliyor (`rolesForTab`).

| # | Bulgu | Önem |
|---|---|---|
| 6 | Şifremi unuttum / şifre değiştirme yok. Yönetici açtığı hesapların şifresi uygulamadan değiştirilemiyor | O |
| 7 | Yönetici ekranında kullanıcı yönetimi eksik: reddedilen hesabı yeniden değerlendirme, rol değiştirme, hesabı kapatma/silme yok (tasarım gereği reddedilen kendiliğinden yeniden açılmaz; ama yönetici de uygulamadan açamaz) | O |
| 8 | "Oturumu kapat" (kullanıcı satırında) onay sorusu olmadan hemen çalışır | D |
| 9 | Giriş ekranında klavye: `KeyboardAvoidingView` Android'de `behavior` almıyor (`undefined`); alanlar klavyenin altında kalabilir (kodda görüldü) | O |
| 10 | Google dönüş bağlantısı Android'de yönlendiriciye ulaşırsa `app/google.tsx` ana sayfaya yönlendirir; giriş ekranı yeniden kurulur ve sonuç mesajı kaybolabilir. Telefonda denenmedi | O |
| 11 | `mobile/README.md` hâlâ "Google ile giriş: Aşama 2, Expo Go ile çalışmaz" diyor; artık yanlış (tarayıcı tabanlı akış Expo Go'da çalışacak şekilde yazıldı, denenmedi) | D |

## 3. Erişilebilirlik

| # | Bulgu | Önem |
|---|---|---|
| 12 | `FormField` etiketi yalnız görünür metin; `TextInput`'a `accessibilityLabel` verilmiyor. Ekran okuyucu alanı adsız okur (uygulamadaki tüm form alanları etkilenir) | Y |
| 13 | `accessibilityLabel` sayısı çok az: Kullanıcılar, Ayarlar, Sistem, Özet, Randevu, Hasta seç/kimlik/maske adımlarında hiç yok; yalnız giriş, rapor adımı, dosya kartı ve birkaç yerde var | O |
| 14 | Renk dışında durum göstergesi eksik yerler (gönderilenlerde durum yalnız metin; sistem ekranında renkli etiketler metinle birlikte, uygun) | D |
| 15 | Koyu/açık tema kontrastı ve büyük yazı boyutunda taşma ölçülmedi | O |

## 4. Durumlar ve geri bildirim

| # | Bulgu | Önem |
|---|---|---|
| 16 | Çekip yenileme: Özet, Dosyalar, Kullanıcılar, Sistem'de var; Gelen kutusu, Gönderilenler, Randevu'da yok | O |
| 17 | `YeniHastaEkrani`: rapor sunucuya eklenemezse taslak cihazda saklanıyor ve "Cihazdaki taslaklar" listesinde görünüyor, ama taslakla yalnız **metni görme** ve **silme** yapılabiliyor; sunucuya yeniden gönderme/devam etme yok. Gerçek telefonda denenmedi | O |
| 18 | Alt sekme çubuğu: Gelen kutusu ve (yeni) Kullanıcılar rozetleri var; Gönderilenler'de durum değişikliği (onaylandı/reddedildi) rozeti yok | D |

## 5. Denenmemiş ve doğrulanamayanlar

- Maske editörü (`MaskeEditoru`) ve fotoğraf çekme akışı gerçek cihazda denenmedi (README açık iş).
- Çok küçük ekran, yatay yön, büyük yazı boyutu ve ekran okuyucu ile test yapılmadı.
- Performans (uzun hasta listesi, çok sayfalı rapor) ölçülmedi.

## 6. Öneri: öncelik sırası (Betül karar verecek)

1. **Y: 1–4** ekranlarını ortak bileşenlere taşımak (bir "gelen kutusu ve randevu temizliği" işi): hata/boş/yükleniyor durumları, çekip yenileme, kartlar. Bu, hocanın "arayüz son haline gelsin" isteğine en doğrudan karşılık.
2. **Y: 12** `FormField`'a `accessibilityLabel` eklemek (tek satır, bütün formları düzeltir) ve 13'ü gözden geçirmek.
3. **O: 6, 7** şifre değiştirme ve yönetici kullanıcı yönetimi (rol değiştir, yeniden değerlendir).
4. **O: 9, 10** Android klavye ve Google dönüşü; gerçek telefonda deneme.
5. **D: 8, 11, 14, 18** küçük cilalar.
