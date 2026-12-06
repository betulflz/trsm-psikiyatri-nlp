# Devam promptu — 1.12.2026 (OCR ölçümü, yön düzeltmesi, Modal'a hazırlık)

Önce `CLAUDE.md`, `AGENTS.md` ve `HANDOFF.md`'nin son bölümlerini oku. Kullanıcıyla Türkçe, kısa ve net konuş.

GİZLİLİK: `~/trsm_toplu_ocr/` ve `~/trsm_kaggle_paket/` gerçek hasta verisi içerir. OCR metinlerini, dosya adlarını
ve orijinal (maskesiz) sayfaları okuma/yazdırma; yalnız sayılara bak.
İSTİSNA (30.11.2026): Betül, danışmanının hata analizi için MASKELİ sayfa resimlerinin Claude tarafından
görüntülenmesine onay verdiğini söyledi (sözlü aktarım, belgelenmedi). Ben yalnız `~/trsm_kaggle_paket/images/`
altından 7 örnek sayfaya ve küçük kontak sayfalarına baktım; metin aktarmadım, yalnız sayfa görünüşünü anlattım.
Yeniden bakmadan önce sor. HANDOFF.md'ye bu onay için kayıt düşülmesini Betül'e öner (henüz eklenmedi).

## Neredeyiz

**Amaç:** 7.728 sayfalık maskeli arşivi OCR'la metne çevirmek. Öğretmen Qwen3.5-9B (Modal), öğrenci Qwen3.5-2B
(Kaggle'da damıtıldı, LoRA, 1 epoch).

**Ölçüm (126 elle düzeltilmiş test sayfası; 125'i dolu, 1'i boş sayfa):** `spikes/modal_ocr/olcum_degerlendir.py`
kelime düzeyinde hata (düşük iyi). Düzeltilmiş doğru metin: `~/trsm_kaggle_paket/test_duzeltilmis.jsonl`.

| | 9B (öğretmen) | 2B eğitimli | 2B + döngü kesme |
|---|---|---|---|
| Ortalama hata | %45 | %79 | %54 |
| Medyan hata | %44 | %52 | %51 |
| Tarih / doz / ilaç adı yakalama | %58 / %71 / %45 | %42 / %79 / %53 | — |

Bulgular: 9B'nin hatası yaygın (sayfaların yalnız %17'sinde <%20), hata çoğu yanlış okuma. 2B'nin kaybı birkaç
sayfadaki taşmadan (6 sayfada çıktı 1,5 kattan uzun); `dongu_kes` bunu çözüyor (5 sayfa kesildi, hepsi iyileşti,
9B'ye zarar vermedi). Anket sayfaları sorun değil (9B'de %39, diğerlerinde %47). Basılı formlar iyi, yoğun el
yazısı tablolar, bir fotoğrafta iki belge, üstü çizili satırlar kötü. **Yan çevrilmiş sayfalar belirgin kötü:**
9B medyan %64 (diğerleri %42). Görüntü teknik ölçüleri (çözünürlük, kontrast, mürekkep) hatayı açıklamıyor.

**Yön düzeltmesi (yapıldı):** `spikes/modal_ocr/yon_duzelt.py`. Yan mı: Apple Vision satır kutuları dikse. Hangi yön:
Tesseract'ın formun sabit başlık kelimelerini (TOPLUM, MERKEZ, FORMU...) daha çok bulduğu yön. Test sayfalarında
doğrulandı (kontak sayfasında hepsi dik). Bırakılan yöntemler betik başında yazılı (OSD, OCR güveni, Vision karakter
sayısı, QR).
- Tüm arşiv: 7.728 sayfa, 1.339 yan; 1.138'i döndürüldü (426×90°, 712×270°), 201'inin yönü belirsiz kaldı (DÖNDÜRÜLMEDİ).
- Orijinaller: `~/trsm_toplu_ocr/sayfalar_yonsuz/` (1.138 dosya). Günlük: `~/trsm_toplu_ocr/yon_duzeltilen.csv`
  (id, R; R = PIL rotate açısı, saat yönünün tersi; geri almak için -R). Betik günlükteki sayfayı tekrar döndürmez.
- `ocr_sonuc.jsonl` yedeği: `~/trsm_toplu_ocr/ocr_sonuc_yedek_*.jsonl` (6.679 satır). Döndürülen sayfalar ve 52 döngü
  sayfası sonuçtan çıkarıldı; dosyada 5.675 sayfa var.

## Bekleyen: Modal çalışması (HENÜZ BAŞLATILMADI)

2.053 sayfa okunacak (1.049 hiç okunmamış + 975 döndürüldüğü için yeniden + 29 döngü). Tahmini ~$9, ~35 dk.
Başlatmadan önce Betül'den şunlar istendi ve YANITLANMADI: (1) Modal panelinde Aralık kredisinin $30 olduğunu ve
kullanım limitinin hâlâ $30 olduğunu doğrulaması (kart $0 kalmalı), (2) başlatma onayı. Onay gelmeden başlatma.

```bash
cd ~/TRSM_Bitirme && caffeinate -i modal run spikes/modal_ocr/toplu_ocr.py
```
Çalışırken 5 dakikada bir sayı raporu iste (Monitor ile). İzleyici komutunda `pgrep -f` başka süreçlerin adını
yakalayabilir; adı kendi betiğine özgü seç.

## Sıradaki adımlar

1. Modal çalışmasını (onayla) bitir. Sonuçları doğrula (sayılar: okunan, döngüde kalan, hata).
2. `veri_seti_hazirla.py`'yi düzelt: `test_duzeltilmis.jsonl` varken paketi silmeyi reddediyor ve düzeltme seçimini
   rastgele yeniden üretiyor. Mevcut `duzeltme_secimi.txt`'yi koru, düzeltilmiş kimlikleri koru, yedek al. Sonra paketi
   yeniden üret (döndürülmüş resimler `sayfalar/`'dan gelir) ve Kaggle veri setinin yeni sürümü olarak yükle (Private).
3. Yeni 9B metinleriyle 16 yan test sayfasında önce/sonra hatayı ölç (`olcum_degerlendir.py --dongu-kes`). Yön
   düzeltmesinin gerçek kazancını sayıyla raporla. Beklenti: genel ortalamada yalnız 2-3 puan.
4. `dongu_kes`'i sunucudaki OCR işçisine (`trsm/mobile_api/ocr.py`) ve toplu hatta ekle. Test yaz.
5. 2B'nin tarih yakalama zayıflığını (%42, 9B'de %58) sayısal olarak araştır (biçim farkı mı, el yazısı mı).
6. İkinci eğitim kararı: öğretmenin kendi hatası %44; 2-3 epoch tek başına tavanı yükseltmez. Önce yön düzeltilmiş
   öğretmen çıktısıyla tavanı yeniden ölç.
7. 201 yönü belirsiz yan sayfa için ek yöntem gerekebilir (ör. sayfa 4 yönde 9B ile okutup form kelimelerine göre seç).
8. `kaggle_damitma.ipynb` yerel kopyasını Kaggle'da çalışan sürüme eşitle (liste tabanlı `Veri`, `hasattr(model,
   'peft_config')` koruması, `TUR = 1`). Kaggle'da çalışan hâli bu klasördeki geçmişte ve özet notlarda var.
9. HANDOFF.md'yi bu oturumun bulgularıyla güncelle; danışman onayı notunu ekle (Betül onaylarsa).
10. Sonra: anket kutuları için ayrı sınıflandırma adımı, GGUF/Ollama'da 2B denemesi, `sayfa_ocr` tablosu,
    gerçek sayfaları Oracle'a taşımadan önce etik/danışman onayı.

## Kaggle

- Defter `trsm-tahmin` (kaggle_tahmin.ipynb): eğitimli 2B için tahminler üretti, `tahmin_egitimli.jsonl` indirilip
  `~/trsm_kaggle_paket/` içine kondu. Eğitimsiz taban modeli ÇALIŞTIRILMADI (isteğe bağlı, `MOD = 'egitimsiz'`, ~45 dk).
- Eğitim defteri `notebook9aa760f77c` ve çıktısı (LoRA: `lora_qwen35_2b_ocr`) silinmemeli; tahmin defteri girdi olarak
  bunu kullanıyor. Veri seti `trsm-kaggle-paket` ve defter çıktıları Private kalmalı (hasta verisiyle eğitilmiş).
- İnteraktif GPU oturumu açık kalmış olabilir; kotayı (haftada ~30 saat) harcamaması için durdurulmalı.
- Kaggle düzenleyicisi taslak oturum dosyaları için indirme düğmesi sunmuyor. Çıktıyı almak için hücre içinde
  base64 `data:` bağlantısı (HTML) çalıştı; Commit'e gerek kalmadı.

## Dosyalar (kod; veri değil)

`spikes/modal_ocr/`: `olcum_degerlendir.py` (ölçüm, `--dongu-kes`), `yon_duzelt.py` (yön), `kaggle_tahmin.ipynb`
(tahmin), `kaggle_damitma.ipynb` (eğitim, yerel kopya güncel değil), `toplu_ocr.py` (Modal), `veri_seti_hazirla.py`,
`duzeltme_araci.py`, `toplu_hazirla.py`.
Ölçüm çıktıları (yalnız sayı ve kimlik): `~/trsm_kaggle_paket/olcum_sonuc/` (`ozet.json`, `sayfa_*.csv`, `yon.csv`).
