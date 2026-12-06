 # Hasta–Doktor Ataması ve Hemşire Akışı — Konu Anlatımı

Hazırlayan: Betül Filiz (Claude yardımıyla) · Tarih: 25.11.2026 · Dal: `mobil-uygulama`
Amaç: Danışmana "bu işte ne yaptık, neden öyle yaptık, nasıl çalışıyor, neleri bilerek yapmadık" sorularını anlatabilmek.

---

## 1. Tek cümlelik özet

Hemşirenin taradığı rapor artık doğrudan kayda girmiyor. Rapor, **hastanın doktorunun gelen kutusuna** düşüyor. Doktoru kimse elle seçmiyor, sistem **günlük randevu listesinden** buluyor. Doktor onaylarsa kayda giriyor, reddederse metin siliniyor. Her doktor **yalnız kendi hastalarını** görüyor. Hemşirenin yetkisi 8 saat sürüyor ve çıkış yapınca hemen bitiyor.

## 2. Neden yaptık? (Problem)

Önceki durumda sistem şöyleydi:

- Hem doktor hem hemşire **bütün hastaları** görebiliyordu.
- Hemşire raporu doğrudan kaydedebiliyordu. Doktor onayı yoktu.
- Hastanın hangi doktora ait olduğu veritabanında hiç tutulmuyordu (434 arşiv hastasının hiçbirinde doktor bilgisi yok).
- Token (giriş anahtarı) sunucuda iptal edilemiyordu. Hemşire çıkış yapsa bile eski token 12 saat çalışabilirdi.

Danışmanın istediği: raporu tarayan kişi çoğunlukla hemşire, ama **asıl yetki doktorda** olmalı. Hemşire sadece aracı. Kötü niyetli bir hemşire bile sistemden çıktığında elinde hiçbir yetki kalmamalı.

## 3. Ana tasarım fikri

Proje sahibinin kararıyla **doktor–hemşire eşleşmesi hiç tutulmuyor**, çünkü bir doktorun hemşiresi gün içinde değişebiliyor. Bunun yerine tek bir bağ var: **hasta → doktor**.

Bu bağı sistem kendisi kuruyor, çünkü hasta randevusunu kendisi alıyor ve hastanın doktoru kapıya gelmeden randevuda belli oluyor. Admin her sabah randevu listesini (Excel/CSV) yüklüyor, sistem hasta adını listede bulup doktoru atıyor.

```
Admin her sabah randevu listesini yükler
        ↓
Hemşire hastanın raporunu fotoğraflar → OCR → metin temizlenir
        ↓
Sistem hastayı randevu listesinde bulur → doktoru atar
        ↓
Rapor "bekleyen rapor" olarak doktorun GELEN KUTUSUNA düşer
        ↓
Doktor düzeltir ve ONAYLAR  →  kayda (belge) girer
Doktor REDDEDER             →  metin silinir, yalnız iz kalır
```

## 4. Roller ve kimin ne yapabildiği

| İşlem | Hemşire | Doktor | Admin |
|---|---|---|---|
| Randevu listesi yüklemek | Hayır | Hayır | **Evet** |
| Yeni hasta açmak | Evet | Evet | — |
| Hasta listesi | Yalnız kendi 8 saatlik penceresi | **Yalnız kendi hastaları** | Yalnız atanmamış hastalar (ad + doğum tarihi, klinik içerik yok) |
| Hasta dosyası, notlar, belgeler | Hayır | **Yalnız kendi hastaları** | Hayır |
| Rapor göndermek | Doktorun gelen kutusuna (202) | Kendi hastasıysa doğrudan kayıt (201) | — |
| Gönderdiği raporu görmek | Yalnız durum, **metin yok** | Evet | — |
| Gelen kutusu: onay / red / düzeltme | Hayır | **Evet** | — |
| Hastanın doktorunu değiştirmek | Hayır | Yalnız kendi hastası | Evet |
| Demo web sayfası | Hayır (401) | Evet | Hayır |

## 5. Parça parça: ne ekledik?

### 5.1 Veritabanı şeması (Görev 1)

5 yeni tablo ve 3 yeni sütun eklendi (`trsm/schema.sql`):

| Tablo | Ne tutar |
|---|---|
| `randevu` | Günlük randevu listesinden yalnız: tarih, **katlanmış** ad-soyad, doğum tarihi, doktor. TC, telefon, adres okunmaz ve yazılmaz. 2 gün sonra silinir. |
| `hasta_doktor` | Hastanın doktoru. `bitis IS NULL` olan satır geçerli doktordur. Eski satırlar silinmez, geçmiş kalır. Veritabanı seviyesinde "bir hastanın aynı anda tek geçerli doktoru olur" kuralı var (kısmi benzersiz indeks). |
| `hemsire_erisim` | Hemşirenin hangi hastaya ne zamana kadar erişimi var (8 saatlik pencere). |
| `bekleyen_rapor` | Doktor onayını bekleyen raporlar. **Doktor sütunu yok**; gelen kutusu, hastanın o anki doktoruna bakılarak hesaplanır. |
| `islem_kaydi` | İz kaydı: kim, ne zaman, ne yaptı. Aranan ad gibi kişisel değerler yazılmaz. |

Yeni sütunlar: `kullanici.randevu_adi` (doktorun hastane sistemindeki adı), `kullanici.oturum_surumu` (token iptali için), `belge.gonderen_kullanici_id` (raporu hangi hemşire taradı).

**Neden "doktor sütunu yok" önemli?** Doktor devredildiğinde bekleyen raporlar kendiliğinden yeni doktora geçer. Ayrıca kötü niyetli biri istekte `doktor_id` gönderip raporu istediği doktora yönlendiremez. Çünkü sistem böyle bir alanı zaten dinlemiyor.

### 5.2 Oturum güvenliği (Görev 2)

- **Oturum sürümü:** Her kullanıcının bir `oturum_surumu` sayısı var. Token bu sayıyı taşıyor. Her istekte sunucu "token'daki sayı = veritabanındaki sayı mı?" diye bakıyor. Çıkış yapınca ya da admin "oturumu kapat" deyince sayı bir artıyor ve o kişinin **bütün eski token'ları anında geçersiz** oluyor.
- **Çıkış uç noktası:** `POST /api/m/cikis`. Hemşirenin açık erişim satırlarını da hemen kapatıyor.
- **Rol bazlı token ömrü:** Hemşire 8 saat, doktor ve admin 12 saat.
- **İz kaydı** altyapısı kuruldu.

### 5.3 Randevu dosyası okuyucusu (Görev 3)

Hastanenin Excel/CSV biçimi bilinmediği için okuyucu **esnek** yazıldı:

- Başlık satırı dosyanın ilk 15 satırında aranıyor (üstte başlık ya da filtre satırı olabilir).
- Başlıklar Türkçe harf katlamasıyla karşılaştırılıyor. "HASTA ADI SOYADI", "Hasta Adı-Soyadı", "hasta adi soyadi" aynı sayılıyor.
- Ad ve soyad ayrı sütunlarda olabilir, birleştiriliyor.
- Tarih ve saat aynı hücrede olabilir. `GG.AA.YYYY`, `GG/AA/YYYY`, `YYYY-AA-GG`, Excel tarih hücresi ve Excel seri sayısı kabul ediliyor. Belirsiz tarihlerde Türkiye biçimi (gün önce) varsayılıyor.
- CSV'de ayraç (`;`, `,`, sekme) ve kodlama (UTF-8, Windows-1254) otomatik bulunuyor.
- Doktor adındaki unvanlar ("Prof. Dr.", "Uzm. Dr." vb.) eşleştirmeden önce siliniyor.
- İptal edilmiş ve boş satırlar atlanıyor.
- **Güvenlik sertleştirmesi:** dosya boyutu ve satır sınırı, zip bombası kontrolü, bozuk CSV için hata. Hata mesajında yalnız **tanınan başlık etiketleri** ve eksik alanlar gösteriliyor, hasta verisi değil.
- **Şablon:** `docs/randevu_sablonu.csv` ve `.xlsx` (4 sütun, 3 sahte örnek satır). Okuyucu hastanenin dosyasını tanımazsa admin bu şablonu kullanıyor.

### 5.4 Atama modülü (Görev 4, `trsm/mobile_api/assignment.py`)

**Eşleştirme kuralı (sistem doktoru nasıl bulur):**

1. Hasta adı ile randevudaki ad, katlanmış biçimde **aynı** olmalı.
2. Randevu **bugün veya dün** olmalı (gece yarısına sarkan işler için). Bugün varsa bugün öncelikli.
3. Randevuda doğum tarihi varsa hastanınkiyle aynı olmalı.
4. **Tek eşleşme** varsa doktor atanır. **Hiç yoksa ya da birden fazlaysa hasta "atanmamış" kalır.** Sistem tahmin yapmaz.

Eşleştirme dört anda çalışıyor: hasta açılınca, hemşire hastayı tam eşleşmeyle bulunca, admin yeni liste yükleyince (bugünün atanmamışları yeniden denenir) ve rapor gönderilince.

**Diğer kurallar:**

- **Doktor hasta açarsa** ve randevu yoksa hasta o doktora atanır. Randevu varsa randevudaki doktora gider. Bu durumda doktor başka doktorun hastasını açmış olur ve onu göremez, ekranda "rapor Dr. X'e gidecek" yazar.
- **Hasta başka doktordan randevu alırsa** hasta yeni doktora geçer, eski doktor görmez. Bu, "doktoru randevu belirler" kararının sonucu.
- **Arşiv hastaları (434 kişi):** Toplu doktor dağıtımı yapılmadı. Bir doktora bağlanana kadar hiçbir doktor bu dosyaları açamaz. Hasta yeniden gelince randevudaki doktor hastayı sahipleniyor. Bu hastalar toplu, adsız istatistiklere girmeye devam ediyor.
- **Doktor değiştirme:** Hastanın o anki doktoru ya da admin yapabilir. Eski satırın `bitis` alanı doldurulur, yeni satır eklenir. Geçmiş silinmez. Başkaları 404 alır.
- **Veritabanı koruması:** Atama tabloları doluyken `drop_schema` (veritabanını sıfırlama) çalışmayı reddediyor. Yani atama verisi yanlışlıkla silinemiyor.

### 5.5 Admin uç noktaları (Görev 5)

- Randevu listesi yükleme, şablon indirme.
- Atanmamış hastalar listesi (yalnız ad, doğum tarihi, açılış zamanı).
- Admin'in doktor ataması ve doktor değiştirmesi.
- Doktorun randevu adını girme, bir kullanıcının oturumunu kapatma.
- Yükleme yanıtında **hasta adı yok**, yalnız sayılar var (eklenen, tanınmayan doktor, hatalı tarih, eşleşen hasta, elle inceleme gereken sayısı).

### 5.6 Doktorun görünürlüğü (Görev 6)

Doktor bir hastayı ancak `hasta_doktor` tablosunda **şu an geçerli** ve **kendisine ait** bir satır varsa görüyor. Geçmişte doktoru olduğu hastayı görmüyor.

- Hasta listesi, dosya, notlar, belgeler: başka doktorun hastası için **404** (403 değil). Çünkü 403 "bu hasta var ama yetkin yok" demek olur ve hastanın var olduğunu sızdırır.
- Yetki denetimi tek bir yardımcı fonksiyonda yapılıyor, uç noktalar dağınık kontrol yazmıyor. Böylece bir yerde unutma riski azalıyor.
- **Demo web sayfası** yalnız doktor rolüne açık. Hemşire 401 alıyor.
- **Kişi düzeyindeki analizler** (tek bir kişinin ilaç zaman çizelgesi, `X-001` kodlu): varsayılan olarak doktor yalnız **kendi hastalarının** çizelgesini görüyor. Çünkü ad olmasa da tek kişinin çizelgesi o kişiyi tanıyan biri için tanınabilir olabilir. `TRSM_KISI_ANALIZI_TUMU=1` ortam değişkeniyle eski davranışa dönülebiliyor. Karar danışmana bırakıldı.
- **Toplu istatistikler** (genel sayılar, trend, semptom sorgusu, ilaç istatistiği) değişmedi, bütün doktorlara açık. Çünkü bunlar adsız ve toplu.
- **Ağ kapısı (network guard):** Demo giriş önbelleği 10 saniyeye indirildi, kimliği olmayan giriş sonucu reddediliyor, hatalı giriş sınırı önbellekten önce kontrol ediliyor. Bunlar güvenlik incelemesinde bulunan "açık kapı" ihtimallerini kapattı.

### 5.7 Hemşire yetki penceresi (Görev 7)

Hemşire bir hastaya ancak **geçerli bir erişim satırı** varsa dokunabiliyor. Bu denetim token'a yazılmıyor, **her istekte veritabanından** yapılıyor. Böylece çıkış yapınca ya da süre dolunca anında bitiyor.

Erişim üç yoldan açılıyor, hiçbirinde insan seçimi yok:

1. Hemşire **yeni hasta açarsa** (8 saat).
2. Hemşire hastayı **ad-soyad + doğum tarihi tam eşleşmesiyle** bulursa. Yarım ad, joker karakter ve listeleme yok. Eşleşme yoksa ya da birden çoksa cevap aynı: `bulundu: false`. Böylece hangi adın kayıtlı olduğu sızmıyor. Arama sınırı: 10 dakikada 20 arama.
3. Hemşire zaten kayıtlı bir hastayı yeniden açmaya çalışırsa ("Bu hastaya ekle").

Hemşire neyi görüyor? Yalnız: hasta kodu, **kısmen gizli ad** (`Ah*** Yı***`), cinsiyet, yaş. Ziyaret sayısı, tarihleri, dosya, notlar, özet: yok.

### 5.8 Gelen kutusu (Görev 8)

- **Hemşire gönderince:** metin sunucuda temizleniyor (kimlik bilgileri maskeleniyor), `bekleyen_rapor` tablosuna yazılıyor, cevap **202** ("bekliyor"). `belge` tablosuna **hiçbir şey yazılmıyor**.
- **Tekrar gönderme koruması:** Aynı `istek_kimligi` tekrar gelirse aynı cevap döner, ikinci kayıt oluşmaz. Aynı kimlikle başka bir hasta için gönderme girişimi reddediliyor (`istek_cakismasi`).
- **Doktor onaylarken:** metni, türü ve tarihi düzeltebilir. Onayda metin **yeniden** temizleniyor (doktor düzeltirken kimlik bilgisi eklemiş olabilir). Rapor mevcut kayıt koduyla (`save_report`) yazılıyor, onaylayan doktor kaydeden olarak, tarayan hemşire "gönderen" olarak saklanıyor. İkinci onay ikinci belge üretmiyor.
- **Reddedince:** metin boşaltılıyor, yalnız iz kalıyor.
- Yalnız hastanın o anki doktoru onaylayıp reddedebiliyor. Başkaları 404 alıyor.
- Son incelemede iki hata bulunup düzeltildi: tekrar gelen isteklerde durumun ve onayın korunması, onay gövdesinin doğrulanması.

### 5.9 Mobil uygulama (Görev 9 ve 10)

- **Hemşire:** "Yeni hasta", "Hasta bul" (ad-soyad + doğum tarihi tam eşleşme), "Gönderdiklerim" (durum listesi, metin yok). Özet ve Dosyalar sekmeleri hemşireye görünmüyor. Rapor gönderince "Dr. X'in onayına gönderildi" (ya da "Doktor atanınca iletilecek") yazıyor.
- **Doktor:** "Gelen kutusu" sekmesi (bekleyen sayısı rozetiyle), rapor inceleme ekranı (Onayla / Reddet, tarih düzenleme), Dosyalar'da yalnız kendi hastaları, hasta dosyasında "Doktoru devret".
- **Admin:** Randevu ekranı (dosya seç, yükle, sonuç sayıları, tanınan başlıklar ve eksikler, şablon paylaşma), atanmamış hastalar ve doktor atama.
- **Çıkış yap** artık sunucuyu çağırıyor (token gerçekten iptal oluyor).

### 5.10 Duman testi ve belgeler (Görev 11)

- `scripts/smoke_assignment_flow.py`: Uçtan uca senaryoyu **yalnız `trsm_test`** veritabanında, yeni bir şemada çalıştırıyor (başka veritabanını reddediyor). İki doktor, bir hemşire, bir admin oluşturuyor. Şablon randevu dosyasını yüklüyor, hemşire hasta açıp rapor gönderiyor, doktor 1 onaylıyor, doktor 2 göremiyor. Beklenen HTTP kodları: **`200 201 202 201 404`**.
- README, HANDOFF ve AGENTS belgeleri güncellendi.

## 6. Neden bu kadar sertleştirme? (Güvenlik incelemesi bulguları)

Geliştirme sırasında bağımsız güvenlik incelemeleri yapıldı. Bulunan ve düzeltilen başlıca sorunlar:

- Aynı ad ve doğum tarihli iki kayıt varsa sistemin tahmin yapıp yanlış doktora atama riski → artık belirsizse atamıyor, admin elle inceleme sayısında gösteriyor.
- Başka bir hastaya zaten bağlanmış randevu satırının "dünkü randevu" gibi yeniden kullanılabilmesi → engellendi.
- Demo girişinde kimliksiz bir sonucun filtreyi tamamen kapatma ihtimali → artık geçerli kullanıcı numarası zorunlu.
- Randevu dosyasında zip bombası ve çok büyük dosya riski → sınırlar eklendi.
- Atama tabloları doluyken veritabanı sıfırlanınca yetki verisinin kaybolması → sıfırlama reddediliyor.

## 7. Test ve doğrulama sonuçları (25.11.2026'da yeniden çalıştırıldı)

| Kontrol | Sonuç |
|---|---|
| Python testleri (`uv run pytest`) | **564 geçti**, 0 başarısız (14 sklearn uyarısı) |
| Mobil testler (`npx jest`) | **25 paket, 107 test geçti** |
| TypeScript (`tsc --noEmit`) | Temiz |
| Uçtan uca duman testi | `200 201 202 201 404` (beklenen) |
| `trsm_v2` yeni tablolar | `hasta_doktor` 0, `randevu` 0, `bekleyen_rapor` 0 (beklenen: henüz kullanılmadı) |
| `trsm_v2` mevcut veri | belge 3017, ziyaret 16988, ilaç 18140, semptom 52640, hasta 434 (değişmedi) |

Bütün yazma testleri `trsm_test` veritabanında ve **sahte** verilerle yapıldı. Gerçek hasta verisi okunmadı ve gerçek veritabanına yazılmadı.

## 8. Bilerek yapılmayanlar ve açık konular

Hocaya dürüstçe söylenmesi gerekenler:

1. **Gerçek randevu dosyası henüz görülmedi.** Okuyucu tahmine dayalı ve esnek. Gerçek dosyanın yalnız başlık satırı gelince gerekirse başlık eş anlamlıları eklenecek.
2. **Kişi düzeyindeki analizlerin kapsamı danışmanla kararlaştırılacak.** Şu an güvenli taraf (doktor yalnız kendi hastalarını görür). İstenirse tek ortam değişkeniyle açılır.
3. **Oracle sunucusuna taşınmadı.** Her şey yerelde (`trsm_v2`) çalışıyor. Sunucuda hâlâ eski sahte veri ve eski akış var.
4. **Mobil akış fiziksel telefonda denenmedi.** Yalnız otomatik testler ve duman testi var.
5. **Hemşire hesabı ortak (demo).** Gerçek kullanımda her hemşireye kişiye özel hesap açılmalı. Aksi halde iz kaydında "kim yaptı" bilgisi anlamsız kalır.
6. **Yerel sunucu yeniden başlatılmadı.** Başlangıçta gerçek semptom indeksini yüklediği için gizlilik gereği Claude tarafından başlatılmadı. Yeni şema sütunları doğrudan veritabanına uygulandı. Sunucuyu sen kendi terminalinde yeniden başlatabilirsin.
7. **Randevu adı hesapta elle girilmeli.** Her doktor hesabı için admin "randevudaki adı" alanını bir kez doldurmalı. Yoksa o doktorun randevuları "tanınmayan doktor" sayılır.
8. **Kabul edilen risk:** Adı ve doğum tarihini bilen hemşire o hastaya "rapor gönderme" erişimi alır. Bu bilerek böyle, çünkü kağıt elindeki hemşire bu bilgiyi zaten biliyor. Erişim dosya içeriğini göstermiyor ve gönderilen her şey doktor onayından geçiyor.
9. **Arşiv hastalarında yalnız adla eşleşme** mümkün (doğum tarihi kayıtlı değil). Aynı adlı iki kişi olursa doktor onay ekranında hastayı görüp yanlışsa reddediyor.

## 9. Hocanın sorabileceği sorular ve kısa cevaplar

**Hemşire kötü niyetli olsa ne yapabilir?**
Yalnız kendi 8 saatlik penceresindeki hastalara rapor gönderebilir. Dosya, not ya da geçmiş göremez, yarım adla arama yapıp hasta listeleyemez. Gönderdiği her şey doktor onayından geçer, her adım iz kaydına yazılır. Çıkış yapınca ya da süre dolunca erişimi anında biter.

**Doktor başka doktorun hastasını görebilir mi?**
Hayır. Adres çubuğuna hasta numarası yazsa bile 404 alır. Hastanın var olup olmadığı bile sızmaz.

**Doktoru kim seçiyor?**
Kimse. Randevu listesinden sistem buluyor. Belirsizse (eşleşme yok ya da birden fazla) tahmin yapmıyor, hasta "atanmamış" kalıyor ve admin elle atıyor.

**Doktor değişirse bekleyen raporlara ne olur?**
Gelen kutusu hastanın o anki doktoruna bakılarak hesaplandığı için rapor kendiliğinden yeni doktora geçer.

**Randevu listesindeki TC ve telefon ne oluyor?**
Okunmuyor, veritabanına yazılmıyor. Yüklenen dosya diske de yazılmıyor, bellekte okunuyor. Ad katlanmış biçimde saklanıyor ve satırlar 2 gün sonra siliniyor.

**Token çalınırsa?**
Her kullanıcının oturum sürümü var. Çıkış ya da admin "oturumu kapat" deyince sayı artıyor ve eski token'lar anında geçersiz oluyor. Hemşire token'ı zaten 8 saatte bitiyor.

**Neden 404, neden 403 değil?**
403 "bu kaynak var ama izniniz yok" demek. 404 ise hiçbir şey söylemiyor. Hasta verisinde varlığın kendisi de bilgi olduğu için 404 seçildi.

**Gerçek veriyle kullanıma hazır mı?**
Hayır, bilerek. Önce danışman/etik onayı, gerçek randevu dosyasının başlık incelemesi, kişiye özel hemşire hesapları ve fiziksel telefonda deneme gerekiyor. Sunucuya taşıma ayrı bir karar.

## 10. Kaynak dosyalar (gerekirse göstermek için)

- Tasarım: `docs/superpowers/specs/2026-11-24-hasta-doktor-atama-design.md`
- Plan (11 görev): `docs/superpowers/plans/2026-11-24-hasta-doktor-atama.md`
- Şema: `trsm/schema.sql` (satır 270 ve sonrası)
- Kod: `trsm/mobile_api/` altında `assignment.py`, `appointment_file.py`, `nurse_access.py`, `inbox.py`, `audit.py`, `patients.py`, `network_guard.py`
- Mobil: `mobile/src/features/gelen-kutusu/`, `gonderilenler/`, `admin/RandevuEkrani.tsx`
- Duman testi: `scripts/smoke_assignment_flow.py`
- Randevu şablonu: `docs/randevu_sablonu.csv`, `docs/randevu_sablonu.xlsx`
