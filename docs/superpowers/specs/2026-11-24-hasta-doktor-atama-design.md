# Hasta–doktor ataması (randevuya göre) ve hemşirenin en az yetkiyle çalışması — tasarım

Tarih: 24.11.2026 · Proje sahibi: Betül Filiz · Önceki iş: `2026-11-11-yeni-rapor-akisi-design.md` (yeni rapor akışı, `trsm_v2`)

## 1. Amaç ve neden

Kağıtları tarayıp OCR'a gönderen kişi genelde hemşire. Danışmanın isteği şu:

- Hemşirenin taradığı rapor, **o hastanın doktoruna** gitsin.
- **Asıl yetki doktorda** olsun. Hemşire yalnızca aracıdır: doktor seçmez, raporu kendisi kesinleştiremez, gönderdiği raporu sonradan göremez.
- Hemşire kötü niyetli olabilir. Sistemden çıktığında elinde **hiçbir yetki kalmamalı**.

Bir doktorun hemşiresi gün içinde bile değişebiliyor. Bu yüzden doktor–hemşire eşleşmesini bir insanın kurması istenmiyor (proje sahibinin kararı).

Hasta randevusunu kendisi alıyor. Bu yüzden hastanın doktoru, hasta kapıya gelmeden **randevuda belli oluyor**.

**Çözüm:**
1. Doktor–hemşire bağı **hiç tutulmaz**.
2. Tek bağ **hasta → doktor** bağıdır. Bu bağı sistem, admin'in her sabah yüklediği **günlük randevu listesinden** kendisi kurar. Kimse doktor seçmez.
3. Hemşirenin taradığı rapor, hastanın doktorunun **gelen kutusuna** düşer. Doktor onaylarsa kayda girer.
4. **Her doktor yalnız kendi hastalarını görür.**

Bugünkü durum (kodda doğrulandı):
- `hasta` tablosunda doktor ya da randevu bilgisi yok. Arşivdeki 434 hastanın hiçbirinin doktoru kayıtlı değil.
- `kullanici.rol` ∈ {admin, doktor, hemsire}. Bütün klinik uç noktalar `CLINICAL_ROLES = ("doktor", "hemsire")` ile açık. Hem doktor hem hemşire **bütün** hastaları görüyor. Hemşire `POST /raporlar` ile raporu doğrudan kaydedebiliyor.
- Demo web sayfası (`demo_server.py`, HTTP Basic) hemşire hesabını da kabul ediyor.
- Token durumsuz (itsdangerous, 12 saat). Sunucu tarafında çıkış ya da iptal yok.

## 2. Hedefler, hedef olmayanlar, istenmeyen sonuçlar

**Hedefler**
- Admin günlük randevu listesini (Excel/CSV) yükler. Sistem hastayı listeden bulup doktorunu **kendisi** atar.
- Her doktor yalnız kendi hastalarının dosyasını, notlarını ve raporlarını görür.
- Hastanın doktorunu, hastanın o anki doktoru ya da admin **değiştirebilir**. Değişiklik geçmişiyle saklanır.
- Hemşirenin taradığı rapor doktorun gelen kutusuna düşer. Doktor metni, türü ve tarihi düzeltip **onaylar** ya da **reddeder**.
- Hemşire yalnız kendi yetki penceresindeki hastaları görür: bugün kendi açtığı hastalar ve ad-soyad + doğum tarihiyle **tam eşleşen** hasta.
- Hemşirenin yetkisi 8 saat sürer ve her istekte sunucuda yeniden denetlenir. Çıkış yapınca hemen biter.
- Hemşirenin işlemleri ve atama değişiklikleri kayda geçer.

**Hedef olmayanlar**
- Hastanenin randevu sistemine (MHRS vb.) canlı bağlantı. Liste elle dışa aktarılıp yüklenir.
- Ekip, nöbet çizelgesi, yük dengeleme. Doktoru randevu belirler.
- Arşivdeki 434 hastaya toplu doktor dağıtımı. Arşiv hastası yeniden geldiğinde doktor alır (§4.5).
- Toplu, adsız analizlerin (semptom sorgusu, ilaç istatistiği, tedavi geçişi) kapsamını daraltmak. Bunlar bütün verinin istatistiğidir ve bütün doktorlara açık kalır (§5.5).
- OCR, tür bulma ve kayıt yazımının iç mantığı. `save_report` olduğu gibi kullanılır.
- Oracle sunucusuna taşıma. Yerelde (`trsm_v2`) çalışır.

**İstenmeyen sonuçlar (teknik olarak çalışsa bile başarısızlık sayılır)**
- Hemşire bir raporu doktor onayı olmadan `belge` ya da tür tablolarına yazdırabilir.
- Hemşire ya da bir doktor, istekte `doktor_id` göndererek raporu istediği doktora yönlendirebilir.
- Bir doktor başka bir doktorun hastasının dosyasını, notunu ya da belgesini açabilir (adres çubuğuna id yazarak bile).
- Hemşire hasta listesinde gezinebilir ya da yarım adla arama yaparak hastaları tek tek bulabilir.
- Hemşire çıkış yaptıktan ya da süresi dolduktan sonra eski token'la iş yapabilir.
- Randevu listesindeki kimlik bilgisi (TC, telefon) veritabanına yazılır ya da liste sonsuza kadar saklanır.
- Doktor değişince bekleyen raporlar eski doktorda kalır ya da kaybolur.
- Arşiv verisi değişir ya da `run_typed_pipeline.py` bozulur.

## 3. Roller ve yetkiler (özet)

| İşlem | Hemşire | Doktor | Admin |
|---|---|---|---|
| Randevu listesi yüklemek | ❌ | ❌ | ✅ |
| Yeni hasta açmak | ✅ (doktoru randevudan bulunur) | ✅ (randevu yoksa kendisine atanır) | — |
| Hasta listesi | Yalnız kendi yetki penceresi (§6) | **Yalnız kendi hastaları** | Yalnız atanmamış hastalar (ad + doğum tarihi, klinik içerik yok) |
| Hasta dosyası, notlar, belgeler | ❌ | **Yalnız kendi hastaları** | ❌ |
| Toplu, adsız analizler (özet, demo sayfası) | ❌ | ✅ | ❌ (bugünkü gibi) |
| Fotoğraf çekip OCR'a göndermek | ✅ | ✅ | — |
| Raporu gönderme | Doktorun gelen kutusuna | Kendi hastasıysa doğrudan kayıt, değilse yetkisi yok | — |
| Gönderdiği raporu sonradan görmek | Yalnız durum, metin yok | ✅ (kendi hastası) | — |
| Gelen kutusu: onay, red, düzeltme | ❌ | ✅ (kendi hastaları) | — |
| Hastanın doktorunu değiştirmek | ❌ | ✅ (yalnız kendi hastası) | ✅ |
| Atanmamış hastaya doktor vermek | ❌ | ❌ | ✅ |

## 4. Hasta → doktor ataması (randevuya göre)

### 4.1 Doktor hesabıyla randevudaki ad nasıl eşleşir?

Randevu listesinde doktor, hastane sistemindeki adıyla yazar ("Uzm. Dr. Ayşe Yılmaz" gibi). `kullanici` tablosuna yeni bir sütun eklenir: `randevu_adi TEXT UNIQUE`. Admin bunu doktor hesabını açarken **bir kez** girer. Eşleştirme Türkçe harf katlamasıyla ve boşluk normalleştirmesiyle yapılır, bugünkü `_fold_name` ile aynı yoldan. Listede `randevu_adi` ile eşleşmeyen bir doktor adı varsa, yükleme sonucunda "tanınmayan doktor: N satır" olarak bildirilir. O satırlar atlanır.

### 4.2 Randevu listesi

```sql
CREATE TABLE IF NOT EXISTS randevu (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    tarih TEXT NOT NULL,                     -- randevu günü (Türkiye günü, YYYY-AA-GG)
    ad_soyad_katli TEXT NOT NULL,            -- katlanmış ad-soyad (eşleştirme anahtarı)
    dogum_tarihi TEXT,                       -- listede varsa
    doktor_id INTEGER NOT NULL REFERENCES kullanici(id),
    hasta_id INTEGER REFERENCES hasta(id),   -- eşleşince dolar
    yukleme_zamani TEXT NOT NULL,
    yukleyen_kullanici_id INTEGER NOT NULL REFERENCES kullanici(id)
);
CREATE INDEX IF NOT EXISTS idx_randevu_eslesme ON randevu (tarih, ad_soyad_katli);
```

- **Yükleme:** `POST /api/m/randevular` (yalnız admin, `multipart` dosya). Excel (`.xlsx`) ya da CSV kabul edilir. Dosya en fazla 5 MB ve 5000 satır olabilir.
- **Dosya biçimi tahmine dayanır (§4.2.1).** Hastanenin dışa aktarım biçimi bilinmiyor. Okuyucu, farklı yazılmış başlıkları tanıyacak şekilde esnek kurulur. Okuyucunun tanıyamadığı dosyalar için bir **şablon dosyası** verilir.
- **Yalnız gerekli alanlar saklanır.** Dosyada TC, telefon, adres gibi sütunlar olsa bile okunmaz ve yazılmaz. Ad, eşleştirme için katlanmış biçimde saklanır.
- **Aynı günün listesi yeniden yüklenirse** o güne ait eşleşmemiş satırlar silinir ve yerine yenileri yazılır. Eşleşmiş satırlar korunur.
- **Saklama süresi:** Randevu satırları **2 gün** sonra silinir. Temizlik her yüklemede ve sunucu açılışında çalışır. Atama sonucu `hasta_doktor` tablosunda kalır, randevu listesinin kendisi kalmaz.
- Yanıt: `{eklenen, taninmayan_doktor, bos_satir, hatali_tarih, eslesen_hasta, bulunan_sutunlar}`. `bulunan_sutunlar`, hangi başlığın hangi alana eşlendiğini gösterir (örn. `{"ad_soyad": "Hasta Adı Soyadı", "doktor": "Hekim"}`). Başlıklar hasta verisi değildir. Yanıtta hiçbir hasta adı yer almaz.

#### 4.2.1 Randevu dosyası okuyucusu (biçim tahmini)

Hastane sistemlerinin dışa aktarımlarında genelde şunlar görülür: üstte başlık ya da filtre satırları, birleştirilmiş hücreler, adın tek sütunda ya da "Adı" ve "Soyadı" olarak iki sütunda yazılması, tarih ile saatin aynı hücrede durması. Okuyucu bunların hepsini kaldıracak şekilde kurulur. Gerçek dosya geldiğinde yalnız **eş anlamlı başlık listesine** yeni bir başlık eklemek yetmelidir.

**1. Başlık satırını bulma.** Dosyanın ilk 15 satırı taranır. En az **iki zorunlu alanın** (hasta adı ve doktor) tanındığı ilk satır başlık satırı kabul edilir. Bulunamazsa yükleme şu hatayla durur: `baslik_bulunamadi`, "Hasta adı ve doktor sütunu bulunamadı. Şablon dosyasını kullanın." Hata mesajında dosyadaki başlık satırı adayları gösterilir.

**2. Başlık eşleme.** Başlıklar Türkçe harf katlamasıyla karşılaştırılır. Büyük/küçük harf, nokta, iki nokta ve fazla boşluk yok sayılır. Böylece "HASTA ADI SOYADI", "Hasta Adı-Soyadı" ve "hasta adi soyadi" aynı sayılır.

| Alan | Zorunlu mu? | Tanınan başlıklar (katlanmış biçim, ilk eşleşen kazanır) |
|---|---|---|
| `ad_soyad` | Evet (ya da `ad` + `soyad`) | hasta adi soyadi, hasta ad soyad, adi soyadi, ad soyad, hasta adi, hasta, hasta ismi, isim soyisim |
| `ad` | `ad_soyad` yoksa | adi, ad, isim |
| `soyad` | `ad_soyad` yoksa | soyadi, soyad, soyisim |
| `doktor` | Evet | hekim, hekim adi, hekim adi soyadi, doktor, doktor adi, sorumlu hekim, randevu hekimi, uzman, klinisyen |
| `dogum_tarihi` | Hayır (varsa eşleşme daha kesin olur) | dogum tarihi, d tarihi, dogum t, d tarih, dogum |
| `tarih` | Hayır (yoksa yükleme günü) | randevu tarihi, randevu zamani, randevu, tarih, tarih saat, gun |
| `iptal` | Hayır | durum, randevu durumu, iptal |

- **Okunmayan sütunlar:** TC kimlik no, telefon, adres, protokol no, e-posta ve tanınmayan her sütun okunmadan atlanır. Değerleri hiçbir yerde tutulmaz.
- **`ad` ve `soyad` ayrıysa** boşlukla birleştirilir.
- **`iptal` sütunu varsa:** değeri katlanınca "iptal" ya da "gelmedi" içeren satırlar atlanır.
- **Doktor adındaki unvanlar** eşleştirmeden önce silinir: "Prof. Dr.", "Doç. Dr.", "Dr. Öğr. Üyesi", "Uzm. Dr.", "Op. Dr.", "Dr.", "Psk.". Böylece `randevu_adi` alanına yalnız "Ayşe Yılmaz" yazmak yeterli olur.

**3. Tarih okuma.** Şu biçimler kabul edilir: `GG.AA.YYYY`, `GG/AA/YYYY`, `GG-AA-YYYY`, `YYYY-AA-GG`; bunların sonunda saat (`SS:DD` ya da `SS:DD:ss`) olabilir. Excel tarih hücresi (`datetime`) ve Excel seri sayısı da kabul edilir. Gün ile ayın yeri belirsizse (`03/04/2026` gibi) **Türkiye biçimi (gün önce)** varsayılır. Okunamayan tarih o satırı atlatır ve `hatali_tarih` sayısına eklenir. Okunamayan doğum tarihi ise satırı atlatmaz, yalnız boş bırakılır.

**4. CSV ayrıntıları.** Ayraç otomatik bulunur (`;`, `,` ya da sekme). Türkçe Excel genelde `;` kullanır. Kodlama önce `UTF-8` (BOM'lu ya da BOM'suz), olmazsa `Windows-1254` olarak denenir.

**5. Şablon dosyası.** `docs/randevu_sablonu.csv` ve `.xlsx`: `Randevu Tarihi;Hasta Adı Soyadı;Doğum Tarihi;Hekim`. İçinde 3 **sahte** örnek satır bulunur. Okuyucu hastanenin dosyasını tanımazsa admin bu dört sütunu şablona kopyalayıp yükler. Admin ekranında "Şablonu indir" bağlantısı olur.

**6. Gerçek dosya gelince.** Proje sahibi, Claude'a yalnız **başlık satırını** (ve gerekirse üstteki başlık dışı satırların sayısını) verir. Hasta satırları gösterilmez. Gerekirse eş anlamlı başlık listesine yeni girdiler eklenir ve testi yazılır.

**Testler, sahte dosyalarla:** başlığın 1. ve 5. satırda olması; ad ile soyadın ayrı sütunlarda olması; unvanlı doktor adı; tarih ile saatin aynı hücrede olması; Excel seri sayısı; `;` ayraçlı, `Windows-1254` kodlamalı CSV; TC ve telefon sütunu içeren dosya (veritabanında bu değerlerin geçmediği doğrulanır); iptal edilmiş satır; zorunlu sütun eksik olunca `baslik_bulunamadi`.

### 4.3 Atama tablosu

```sql
CREATE TABLE IF NOT EXISTS hasta_doktor (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    hasta_id INTEGER NOT NULL REFERENCES hasta(id),
    doktor_id INTEGER NOT NULL REFERENCES kullanici(id),
    baslangic TEXT NOT NULL,          -- ISO zaman damgası (UTC)
    bitis TEXT,                       -- NULL = hâlâ geçerli
    atama_sekli TEXT NOT NULL CHECK (atama_sekli IN ('randevu', 'doktor_acti', 'degistirildi', 'admin_atadi')),
    randevu_id INTEGER REFERENCES randevu(id) ON DELETE SET NULL,
    atayan_kullanici_id INTEGER REFERENCES kullanici(id)
);
-- Bir hastanın aynı anda tek geçerli doktoru olur:
CREATE UNIQUE INDEX IF NOT EXISTS hasta_doktor_gecerli ON hasta_doktor (hasta_id) WHERE bitis IS NULL;
```

`doktor_id` alanına yalnız `rol = 'doktor'` olan bir kullanıcı yazılabilir. Bu denetim uygulama katmanında yapılır ve testle korunur.

### 4.4 Eşleştirme kuralı: sistem doktoru ne zaman, nasıl bulur?

**Eşleşme:** Hasta adı ile randevudaki adın katlanmış biçimleri aynı olmalı. Tarih olarak **bugün** ya da **dün** kabul edilir (gece yarısına sarkan işler için). Randevuda doğum tarihi varsa, o da hastanın doğum tarihiyle aynı olmalı.

**Tek eşleşme** varsa, randevunun doktoru atanır (`atama_sekli = 'randevu'`). **Hiç eşleşme yoksa ya da birden çok eşleşme varsa** (örneğin aynı gün aynı adlı iki randevu) hasta **atanmamış** kalır. Sistem tahmin yapmaz.

Eşleştirme şu anlarda çalışır:
1. Hemşire ya da doktor **yeni hasta açtığında**.
2. Hemşire hastayı **tam eşleşmeyle bulduğunda** (§6.2) ve hastaya bugün ya da dün tarihli bir randevu düştüğünde.
3. Admin **yeni liste yüklediğinde**: bugünün atanmamış hastaları yeniden denenir. Liste hasta geldikten sonra yüklenirse sorun çıkmaz.
4. Doktoru olmayan bir hastaya **rapor gönderildiğinde**.

**Doktor hasta açarsa** ve randevu bulunamazsa, hasta o doktora atanır (`doktor_acti`). Randevu bulunursa randevudaki doktora atanır. Doktor başka bir doktorun hastasını açmış olur ve o hastayı göremez. Bu durumda ekranda "Bu hasta Dr. X'in randevusunda, rapor ona gidecek" yazar.

**Hasta başka bir doktordan randevu alıp gelirse** (geçerli doktoru X, bugünkü randevusu Y'de), atama Y'ye geçer. X'in satırı kapanır, Y'nin satırı `randevu` olarak açılır. Bekleyen raporlar da Y'ye geçer (§7.1). X bu hastayı artık görmez. Bu, "doktoru randevu belirler" kararının sonucudur. Bkz. §10, karar 4.

**Atanmamış hasta:** Hemşire bu hastaya rapor gönderebilir. Rapor gelen kutusunda doktorsuz bekler. Atama yapıldığı anda o doktorun gelen kutusunda görünür. Admin `GET /api/m/atanmamis` ile atanmamış hastaları görür. Bu listede yalnız ad, doğum tarihi ve açılış zamanı vardır. Admin `PUT /hastalar/<id>/doktor` ile atama yapar (`admin_atadi`). Bu, sistemin karar veremediği istisnai durum içindir.

### 4.5 Arşiv hastaları

Arşivdeki 434 hastaya toplu atama yapılmaz. **Bir doktora bağlanana kadar bu dosyaları hiçbir doktor açamaz.** Bu hastalar toplu, adsız analizlere girmeye devam eder.

Arşiv hastası yeniden geldiğinde, hemşire onu tam eşleşmeyle bulur ya da "yeni hasta" açar (§6.2). Hemşire "yeni hasta" açarsa, yinelenen kayıt denetimi arşivdeki kaydı yakalar. Ardından §4.4'teki kural çalışır ve randevudaki doktor hastayı **sahiplenir**. O andan sonra doktor, hastanın bütün arşiv geçmişini görür.

### 4.6 Doktor değiştirme

`PUT /api/m/hastalar/<id>/doktor` ve gövde `{"doktor_id": …}`.
- Yetkisi olanlar: hastanın **o anki** doktoru ve admin. Diğer herkes 404 alır.
- Hedef kişi `rol = 'doktor'` olmalıdır.
- Tek işlemde: eski satırın `bitis` alanı doldurulur, yeni satır `degistirildi` (doktor yaptıysa) ya da `admin_atadi` olarak, `atayan_kullanici_id` ile eklenir.
- Devreden doktor hastayı artık göremez. Ekranda "Devredince bu hastayı göremeyeceksiniz" uyarısı çıkar.

## 5. Doktorun görünürlüğü

### 5.1 Kural

Bir doktor bir hastayı ancak `hasta_doktor` tablosunda o hasta için `bitis IS NULL AND doktor_id = ben` satırı varsa görür. Geçmişte doktoru olduğu hastayı görmez.

### 5.2 Etkilenen uç noktalar

- `GET /hastalar`: yalnız kendi hastaları.
- `GET /hastalar/<id>`, `/hastalar/<id>/notlar`, `/hastalar/<id>/belgeler`, `GET /belgeler/<id>`: kendi hastası değilse **404** döner. 403 kullanılmaz, çünkü hastanın var olup olmadığı da sızdırılmamalı.
- Yetki denetimi tek bir yardımcı fonksiyonda yapılır (`can_view_patient(conn, user, hasta_id)`), bütün uç noktalar bunu çağırır. Her uç nokta için "başka doktorun hastası → 404" testi yazılır.

### 5.3 `/ozet`

Bu uç nokta bugün bütün veritabanının sayılarını döndürüyor. Bu sayılar adsız olduğu için değişmez.

### 5.4 Demo web sayfası

Demo sayfası artık yalnız `rol = 'doktor'` hesaplarına açılır. Hemşire 401 alır.

### 5.5 Adsız, kişi düzeyindeki analizler

`/api/tedavi-gecis-hastalar`, `/api/hasta-tedavi-gecis` ve `/api/hasta-ilac-trendi` uç noktaları hastaları `X-001` gibi kodlarla gösteriyor, ad göstermiyor. Ama gösterdikleri şey **tek bir kişinin** ilaç zaman çizelgesi. Bu çizelge, o kişiyi tanıyan biri için tanınabilir olabilir.

**Varsayılan (güvenli taraf):** Bu üç uç nokta, oturum açan doktorun **yalnız kendi hastalarını** listeler ve gösterir. Başka bir doktorun hastasının kodu istenirse 404 döner. Toplu, adsız istatistikler (`/api/genel`, `/api/trend`, `/api/sorgu`, `/api/tedavi-gecis-istatistikleri`, `/api/ikinci-gorus`) bütün veriyle çalışmaya devam eder.

Bu davranış `TRSM_KISI_ANALIZI_TUMU=1` ortam değişkeniyle eski haline (bütün kişiler) döndürülebilir. Danışman "araştırma için hepsi görünsün" derse kod değişmeden açılır. Bkz. §10, karar 5.

## 6. Hemşirenin yetki penceresi

### 6.1 Tablo

```sql
CREATE TABLE IF NOT EXISTS hemsire_erisim (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    hemsire_id INTEGER NOT NULL REFERENCES kullanici(id),
    hasta_id INTEGER NOT NULL REFERENCES hasta(id),
    baslangic TEXT NOT NULL,
    bitis TEXT NOT NULL,              -- baslangic + 8 saat; çıkışta "şimdi"ye çekilir
    neden TEXT NOT NULL CHECK (neden IN ('hasta_acti', 'tam_eslesme', 'yinelenen_hasta'))
);
CREATE INDEX IF NOT EXISTS idx_hemsire_erisim ON hemsire_erisim (hemsire_id, bitis);
```

Hemşirenin bir hasta üzerinde iş yapabilmesi için, o hasta için `bitis > şimdi` olan bir erişim satırı bulunmalıdır. Bu denetim **her istekte veritabanında** yapılır, token'ın içine yazılmaz.

### 6.2 Erişim nasıl açılır? (insan seçimi yok)

1. **Hemşire yeni hasta açar** (`POST /hastalar`): hasta oluşturulur, §4.4'teki eşleştirme çalışır, hemşireye o hasta için 8 saatlik erişim açılır (`hasta_acti`). Yanıtta doktorun adı da gelir: "Dr. X'e gidecek" ya da "Randevu bulunamadı, admin atayacak".
2. **Hemşire hastayı tam eşleşmeyle bulur** (`POST /hastalar/bul`, gövde `{"ad_soyad", "dogum_tarihi"}`):
   - Ad-soyad (Türkçe harf katlaması ve boşluk normalleştirmesiyle) **ve** doğum tarihi birebir eşleşmelidir.
   - Eşleşme tek hastaysa erişim açılır (`tam_eslesme`). Yanıtta yalnız `hasta_id`, **kısmen gizli ad** (`Ah*** Yı***`), cinsiyet, yaş ve doktor adı döner.
   - Eşleşme yoksa ya da birden çok hasta eşleşiyorsa yanıt aynıdır: `{"bulundu": false}`. Böylece hangi adın kayıtlı olduğu sızdırılmaz.
   - Yarım ad, joker karakter ve listeleme yoktur.
   - Arama sınırı: hemşire başına 10 dakikada 20 arama. Aşılırsa 429 döner.
3. **Hemşire zaten kayıtlı bir hastayı yeniden açmaya çalışır** (`hasta_var`, 409): Hemşire için yanıt, tam eşleşmedeki gibi kısmen gizli adla döner ve erişim açılır (`yinelenen_hasta`). Hemşire "Bu hastaya ekle" diyerek devam eder. Arşiv hastalarında `ad_soyad` boş, ad `dosya_adi` içinde olduğu için yinelenen kayıt denetimi **yalnız adla** eşleşir. Bu, doğum tarihi kayıtlı olmayan arşiv hastaları için tek yoldur (§9).

### 6.3 Erişim nasıl biter?

- 8 saat dolunca kendiliğinden biter.
- Hemşire çıkış yaptığında (`POST /api/m/cikis`) bütün açık erişim satırlarının `bitis` alanı "şimdi" yapılır.
- Token iptali için `kullanici` tablosuna yeni bir sütun eklenir: `oturum_surumu INTEGER NOT NULL DEFAULT 0`. Token `{"uid", "sv"}` taşır. `requires` her istekte `sv == oturum_surumu` olup olmadığına bakar. Çıkış ya da admin "oturumu kapat" işlemi bu sayıyı bir artırır, o kişinin bütün eski token'ları anında geçersiz olur.
- Hemşire token'ının ömrü **8 saattir**. Doktor ve admin için 12 saat olarak kalır.

### 6.4 Hemşire neyi görür?

- `GET /hastalar`: yalnız geçerli erişimi olan hastalar listelenir. Adlar kısmen gizlidir.
- Hasta dosyası, notlar, belgeler, `/ozet`, demo sayfası ve `/api/*`: **kapalı**.
- `GET /api/m/gonderdiklerim`: hemşirenin son 8 saatte gönderdiği raporlar listelenir. Her satırda zaman, kısmen gizli ad, tür kodu ve durum (`bekliyor/onaylandi/reddedildi`) bulunur. **Metin yoktur.**

## 7. Gelen kutusu (bekleyen rapor)

### 7.1 Tablo

```sql
CREATE TABLE IF NOT EXISTS bekleyen_rapor (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    hasta_id INTEGER NOT NULL REFERENCES hasta(id),
    gonderen_kullanici_id INTEGER NOT NULL REFERENCES kullanici(id),
    istek_kimligi TEXT NOT NULL,
    form_kodu TEXT REFERENCES form_turu(kod),
    onerilen_form_kodu TEXT REFERENCES form_turu(kod),
    rapor_tarihi TEXT NOT NULL,
    sayfalar JSONB NOT NULL,                           -- sunucuda temizlenmiş metin (§8)
    durum TEXT NOT NULL DEFAULT 'bekliyor' CHECK (durum IN ('bekliyor', 'onaylandi', 'reddedildi')),
    gonderme_zamani TEXT NOT NULL,
    karar_veren_kullanici_id INTEGER REFERENCES kullanici(id),
    karar_zamani TEXT,
    belge_id INTEGER REFERENCES belge(id),
    UNIQUE (gonderen_kullanici_id, istek_kimligi)
);
```

**Doktor sütunu yok.** Bir doktorun gelen kutusu, hastanın **o anki** doktoruna bakılarak hesaplanır:

```sql
SELECT br.* FROM bekleyen_rapor br
JOIN hasta_doktor hd ON hd.hasta_id = br.hasta_id AND hd.bitis IS NULL
WHERE hd.doktor_id = :ben AND br.durum = 'bekliyor';
```

Bu yüzden istekte gönderilen bir doktor bilgisinin hiçbir etkisi olmaz. Doktor değiştiğinde bekleyen raporlar da yeni doktorun gelen kutusuna geçer. Atanmamış hastanın raporu, atama yapıldığı anda gelen kutusunda görünür.

### 7.2 Gönderme: `POST /api/m/raporlar` (mevcut uç nokta, davranışı rolle değişir)

Gövde bugünküyle aynıdır.

1. Doğrulama bugünkü `_validate` ile yapılır.
2. Yetki denetlenir:
   - **Hemşire:** geçerli bir `hemsire_erisim` satırı yoksa 403 `erisim_yok`.
   - **Doktor:** hasta kendi hastası değilse 404.
3. Doktorsuz hasta için §4.4'teki eşleştirme bir kez daha denenir.
4. **Doktor** (kendi hastası): bugünkü gibi `save_report` ile doğrudan kaydedilir (201).
5. **Hemşire:** metin `_clean_pages` ile temizlenir, `bekleyen_rapor` tablosuna yazılır, **202** ve `{"durum": "bekliyor", "bekleyen_id", "doktor": "Dr. X" | null}` döner. Aynı `istek_kimligi` tekrar gelirse aynı yanıt (200) döner.

### 7.3 Doktorun işlemleri

- `GET /api/m/gelen-kutusu`: bekleyen raporlar listelenir (hasta adı, tür, tarih, gönderen ad-soyadı, sayfa sayısı).
- `GET /api/m/gelen-kutusu/<id>`: raporun metni sayfa sayfa gösterilir.
- `POST /api/m/gelen-kutusu/<id>/onayla`: gövdede düzeltilmiş `form_kodu`, `rapor_tarihi` ve `sayfalar` gelebilir. Tek işlemde şunlar yapılır:
  - `save_report` çalıştırılır. `kaydeden_kullanici_id` onaylayan doktordur. `istek_kimligi` değeri `onay:<bekleyen_id>` olur, böylece tekrar gelen istek ikinci bir kayıt üretmez.
  - `durum = 'onaylandi'` yapılır, `belge_id` doldurulur.
  - `belge` tablosuna yeni bir sütun eklenir: `gonderen_kullanici_id`. Raporu hemşire taradıysa, hemşirenin kimliği bu sütunda saklanır.
- `POST /api/m/gelen-kutusu/<id>/reddet`: `durum = 'reddedildi'` yapılır, **`sayfalar` boşaltılır**. Metin saklanmaz, yalnız iz kalır.
- Bu uç noktaları yalnız hastanın o anki doktoru kullanabilir. Diğer herkes 404 alır.

## 8. Gizlilik ve iz kaydı

- Metin **gönderirken** temizlenir (`deidentify` ve hastanın kendi adının maskelenmesi). Onay anında `save_report` içinde **yeniden** temizlenir, çünkü doktor metni düzeltmiş olabilir.
- Reddedilen raporun metni silinir.
- Randevu listesinden yalnız ad (katlanmış), doğum tarihi, gün ve doktor saklanır. Bu satırlar **2 gün** sonra silinir. Yüklenen dosya diske yazılmaz, bellekte okunur.
- `islem_kaydi` adında yeni bir tablo eklenir: `kullanici_id, islem, hasta_id, ayrinti JSONB, zaman`. İşlem türleri: `randevu_yukledi` (yalnız sayılar), `hasta_acti`, `hasta_bul` (yalnız bulundu/bulunamadı; aranan ad **yazılmaz**), `rapor_gonderdi`, `rapor_onayladi`, `rapor_reddetti`, `doktor_atandi`, `doktor_degistirdi`, `cikis`. Kayıtları yalnız admin görür. Bu işin mobil ekranı bu kapsamda değil.

## 9. Kabul edilen riskler

- **Adı ve doğum tarihini bilen hemşire o hastaya erişir.** Bu tasarım bilerek böyle: kağıt elinde olan hemşire bu bilgiyi zaten biliyor. Erişim yalnız "rapor gönderme" erişimidir, dosya içeriğini göstermez. Gönderilen her şey doktor onayından geçer ve iz kaydına yazılır.
- **Arşiv hastalarında yalnız adla eşleşme** (§6.2, 3. yol). Aynı ada sahip iki kişi olabilir. Doktor onay ekranında hastayı görür ve yanlışsa reddeder.
- **Randevu listesi yüklenmezse** hastalar atanmamış kalır. Hemşire çalışmaya devam eder, raporlar bekler. Liste yüklenince atamalar kendiliğinden yapılır.
- **Admin hasta adlarını görür.** Yalnız atanmamış hastalar için, klinik içerik olmadan.

## 10. Proje sahibinin kararları

| Konu | Karar |
|---|---|
| Yeni hastayı kim açar? | Genelde hemşire. Doktor da açabilir. |
| Doktor–hemşire eşleşmesi | **Tutulmaz.** İnsan seçimi yok. |
| Hastaya doktor ataması | **Randevudan.** Admin günlük randevu listesini yükler, sistem eşleştirir. |
| Düzeltme | Hastanın doktoru ya da admin "Doktoru değiştir" ile devredebilir. |
| Doktorlar birbirinin hastasını görür mü? | **Hayır.** |
| Arşiv hastaları | İlk rapor geldiğinde randevudaki doktor sahiplenir. O zamana kadar hiçbir doktor dosyayı açamaz. |
| Hemşire erişim süresi | **8 saat.** |
| Hasta başka bir doktordan randevu alırsa | Hasta **yeni doktora geçer**, eski doktor görmez. |
| Adsız, kişi düzeyindeki analizler (`X-001`) | **Karar verilmedi.** Varsayılan güvenli taraf: doktor yalnız kendi hastalarını görür. Ortam değişkeniyle açılabilir (§5.5). Danışmana sorulacak. |
| Randevu dosyasının biçimi | **Bilinmiyor.** Esnek okuyucu + şablon dosyası ile tahmin (§4.2.1). Gerçek başlık satırı gelince eş anlamlı başlık listesi güncellenir. |

## 11. Mobil uygulamadaki değişiklikler

- **Hemşire ana ekranı:** "Yeni hasta", "Hasta bul" (ad-soyad + doğum tarihi), "Bugün gönderdiklerim". Özet ve Dosyalar sekmeleri hemşireye görünmez.
- **Rapor akışı:** bugünkü akış aynı kalır. Kayıt yanıtı 202 ise ekranda "Rapor Dr. X'in onayına gönderildi" (ya da "Doktor atanınca iletilecek") yazar ve metin telefondan silinir.
- **Doktor:** yeni bir "Gelen kutusu" sekmesi (rozetle bekleyen sayısı) ve rapor inceleme ekranı (bugünkü sonuç ekranının aynısı + Onayla / Reddet). Dosyalar sekmesinde yalnız kendi hastaları görünür. Hasta dosyasında "Doktoru değiştir" seçeneği bulunur.
- **Admin:** "Randevu listesi yükle" (dosya seç → sonuç sayıları), "Atanmamış hastalar" (doktor ata). Kullanıcılar ekranında doktor satırında "Randevudaki adı" alanı.
- **Ayarlar:** "Çıkış yap" artık `POST /cikis` çağırır.

## 12. Test planı (özet)

- **Randevu yükleme:** sütun eşlemesi, tanınmayan doktorun sayılması, TC ve telefon sütunlarının yazılmaması, aynı günün yeniden yüklenmesi, 2 günlük temizlik, admin dışındakilerin 403 alması.
- **Eşleştirme:** tek eşleşmede atama, eşleşme yoksa ya da çoklu eşleşmede atanmamış kalma, doğum tarihi uyuşmazlığı, liste sonradan yüklenince bekleyen hastanın atanması, başka bir doktordan randevuda devir, doktorun randevusuz açtığı hastanın kendisine atanması.
- **Doktor görünürlüğü:** bütün hasta uç noktalarında başka doktorun hastası için 404, arşiv hastası için (sahiplenilmeden) 404, devirden sonra eski doktor için 404, `/ozet` sayılarının değişmemesi.
- **Hemşire:** erişimi olmayan hastaya 403, yarım adla aramada `bulundu: false`, çoklu eşleşmede `bulundu: false`, arama sınırında 429, 8 saatten sonra 403, çıkıştan sonra 401, eski token için `oturum_surumu` artınca 401, dosya/özet/demo için 403. Gövdedeki `doktor_id`'nin hiçbir etkisi olmaması.
- **Gelen kutusu:** hemşireden 202 gelmesi ve `belge` satırı oluşmaması, atanmamış hastanın raporunun atama sonrası görünmesi, devirde raporun yeni doktora geçmesi, onayda `belge` oluşması, ikinci onayın ikinci belge üretmemesi, redde metnin boşalması, başka bir doktorun 404 alması.
- Bütün testler `trsm_test` üzerinde ve **sahte** randevu dosyasıyla çalışır. Arşiv verisine dokunulmaz.

## 13. Uygulama sırası (taslak; ayrıntılı plan ayrıca yazılacak)

1. Şema: `randevu`, `hasta_doktor`, `hemsire_erisim`, `bekleyen_rapor`, `islem_kaydi`, `kullanici.randevu_adi`, `kullanici.oturum_surumu`, `belge.gonderen_kullanici_id`.
2. Token sürümü, `/cikis`, hemşire token süresi.
3. Randevu dosyası okuyucusu (`trsm/mobile_api/appointment_file.py`, §4.2.1) ve şablon dosyaları; randevu yükleme, eşleştirme ve atama modülü (`trsm/mobile_api/assignment.py`); doktor değiştirme ve admin ataması.
4. Doktor görünürlüğü: `can_view_patient` ve bütün hasta uç noktaları, demo sayfasının doktora kapatılması, kişi düzeyindeki demo analizlerinin süzülmesi (§5.5).
5. Hemşire yetki penceresi: `hemsire_erisim`, `/hastalar/bul`, yinelenen hasta yolu, `GET /hastalar` filtresi.
6. Gelen kutusu: `POST /raporlar` rol ayrımı, gelen kutusu uç noktaları, onay ve red.
7. İz kaydı.
8. Mobil ekranlar (hemşire, doktor, admin).
9. Yerel duman testi (sahte randevu dosyasıyla), README, HANDOFF.
