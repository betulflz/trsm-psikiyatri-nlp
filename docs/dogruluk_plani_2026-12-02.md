# OCR doğruluk planı (2.12.2026) — UYGULANMADI, onay bekliyor

Amaç: damıtılmış 2B modelin doğruluğunu artırmak. Proje sahibinin hedefi: kendi test verimizde en az %65.
Hasta verisi okunmaz; bütün ölçümler yalnız sayıdır.

## 1. Neredeyiz (125 elle düzeltilmiş test sayfası, kelime hatası, düşük iyi)

| | hata | doğruluk (=1−hata) |
|---|---|---|
| 9B öğretmen | %43,0 | ~%57 |
| 2B (1280 px) | %47,5 | ~%52 |
| **Hedef** | **≤ %35** | **%65** |

Alan bazlı (esnek tarih ölçütü): tarih 9B %64,8 / 2B %59,6; ilaç adı 9B %47,1 / 2B %63,1; doz 9B %70,5 / 2B %79,8.

## 2. Asıl engel

2B'yi eğiten etiketler 9B'nin çıktısı (ortalama %43 hatalı). Öğrenci, öğretmenin hatalarını da öğrenir; tek başına
daha çok epoch ya da çözünürlük bu tavanı aşmaz (2B ilaç adı ve dozda öğretmeni geçti, ama genel hatada geride).
**%65 hedefi için etiket kalitesi artmalı.** Bu bir tahmin: doğrulanmadı, plan bunu ölçerek sınamak üzerine kurulu.

## 3. Hedefi tanımlama (karar gerekir)

%65 hangi ölçüyle? Öneri: iki ölçü birlikte raporlanır.
- Genel: kelime doğruluğu (1 − kelime hatası). Anket kutuları ayrı raporlanır (modeller kutuları yazmıyor).
- Klinik alanlar: tarih, ilaç adı, doz yakalama. Doktorun kullandığı asıl bilgi bunlar; %65'i bu alanlar için
  koymak hem daha anlamlı hem daha ulaşılabilir (tarih ve doz zaten %60–80).

## 4. Adımlar (etki/maliyet sırasıyla) — her biri ayrı ölçülür, sonuç yoksa bir sonrakine geçilmez

**A. Etiket kalitesi — büyük ihtimalle en etkili**
1. Betül ek sayfa düzeltir (`duzeltme_araci.py`). Öneri: **300 sayfa**, test sayfalarından ve hastalarından AYRI (hasta düzeyinde ayrım şart).
2. Öğrenme eğrisi: 0 / 100 / 300 düzeltilmiş sayfa ile eğit, aynı 125 test sayfasında ölç. Eğri yatıksa daha fazla
   düzeltme boşuna; dikse hedefe kaç sayfa kaldığı görülür. (Literatür için de kullanılabilir.)
3. Düzeltilmiş sayfalara ağırlık ver (örneğin 5 kat tekrar) ya da iki aşamalı eğitim: önce 9B etiketleriyle,
   sonra yalnız düzeltilmişlerle ince ayar.

**B. Daha iyi öğretmen (düzeltme gerektirmez, Modal kredisi ister)**
1. 7.700 sayfayı farklı koşullarla (2–3 çözünürlük/yön) yeniden okut ve çıktıları satır/kelime oylamasıyla birleştir.
   Oylama rastgele okuma hatalarını azaltır, sistematik hatalara etkisi sınırlı.
2. Birleştirilmiş etiketlerin kalitesini 125 test sayfasında ölç (öğretmen %43'ten düşüyor mu?). Düşmüyorsa eğitime sokma.
3. Maliyet tahmini: dünkü ölçüme göre ~2.000 sayfa 34 dk ≈ birkaç dolar; tam tekrar kredi bütçesine göre hesaplanmalı.

**C. Görüntü hazırlığı**
1. Yönü belirsiz 201 yan sayfa: 4 yönde okutup form kelimelerine göre seç. Döndürmenin 16 sayfada hatayı %66→%51 indirdiği ölçüldü.
2. Döndürmede kötüleşen 4 sayfanın nedeni: maskeli resme bakmak gerekir, önce Betül'ün izni.

**D. Alana özel sonradan işleme (hedef klinik alanlar)**
1. İlaç sözlüğüne göre yazım düzeltme (sözlükte etken madde adları yok; eklemek literatürle doğrulanmalı).
2. Tarih biçimini normalleştirme ve geçerlilik denetimi (gün/ay aralığı).
3. Etkisi: genel kelime hatasını az, alan yakalamayı çok artırır.

**E. Model tarafı (A–D bitince)**
1. Daha çok epoch, doğrulama kaybına göre erken durdurma.
2. 9B'yi düzeltilmiş etiketlerle ince ayar → yeni öğretmen → 2B'ye damıtma. Pahalı (9B eğitimi A100 sınıfı GPU ister), yalnız A kanıt verirse.

## 5. Ölçüm kuralları
- Test: aynı 125 sayfa, hiç eğitime girmez. Her model aynı ölçütle (`olcum_degerlendir.py`, döngü kesme açık).
- Her deneyde yalnız bir şey değişir (önceki 2B kazancının kaynağı tam bu yüzden ayrıştırılamadı).
- Sonuç tablosu literatür bölümüne doğrudan girebilir (çözünürlük, etiket kalitesi, döndürme ayrı satırlar).

## 6. Dürüst beklenti
%65 garanti değil. 9B'nin kendisi ~%57'de; insan etiketi olmadan %65'e çıkmak olası görünmüyor. Karar noktası:
A.2'deki öğrenme eğrisi. Eğri %65'e yaklaşmıyorsa hedefi klinik alanlara (madde 3) çevirmek gerekir.

## 7. Betül'den gereken kararlar
1. Hedef ölçü: genel kelime mi, klinik alanlar mı, ikisi mi?
2. Kaç sayfa düzeltmeye vakit ayırabilir (öneri 300)?
3. Modal kredisinden öğretmen iyileştirme (B) için ne kadar ayrılabilir?
