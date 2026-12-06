# Devam promptu — 2.12.2026 (2B OCR modeli sonuçları, sıradaki işler)

Önce `CLAUDE.md`, `AGENTS.md` ve `HANDOFF.md`'nin SON bölümlerini ("1.12.2026" ve "1.12.2026 gece") oku.
Kullanıcıyla Türkçe, kısa ve net konuş. Önce ne yapılacağını anlat, sonra yap (kullanıcı bunu açıkça istedi).

GİZLİLİK: `~/trsm_toplu_ocr/` ve `~/trsm_kaggle_paket/` gerçek hasta verisi içerir (OCR metinleri, sayfa resimleri,
`*.jsonl`). Metinleri, dosya adlarını ve maskesiz/maskeli sayfa resimlerini okuma ve yazdırma; yalnız sayılara bak.
Resme bakmadan önce kullanıcıya sor (30.11.2026 sözlü onay yalnız danışmanın hata analizi içindi, belgelenmedi).
Kaggle ekran görüntülerinde veri seti önizlemesi açık olursa metin görünür: kullanıcıya önizlemeyi kapatmasını hatırlat.

## Dünkü durumun özeti (ayrıntı HANDOFF.md'de)

- **Modal toplu OCR bitti.** `~/trsm_toplu_ocr/ocr_sonuc.jsonl`: 7.717 / 7.728 sayfa. 11 sayfa Modal'da iki denemede de
  HTTP 500 verdi (boyutları normal); **bilerek görmezden gelindi.** 60 sayfa döngüde (veri setine girmiyor). Modal'a
  yeni iş gönderme; kredi/limit durumu: kart $0 kaldı.
- **Yön düzeltmesi** (9B, 125 düzeltilmiş test sayfası): döndürülen 16 sayfada hata %66 → %51, genel %44,9 → %43,0.
- **2B modeli (1280 px, Kaggle `trsm-egitim-1280`, LoRA `lora_qwen35_2b_ocr_1280`):** kelime hatası
  9B %43,0 | 2B eski (1024 px) %53,8 | **2B yeni %47,5.** Döndürülmeyen 109 sayfada (aynı resim): 9B %41,8, 2B eski %50,5,
  2B yeni %46,8. Tarih yakalama %52 (9B %60), ilaç adı %63 (9B %48), doz %79 (9B %71). Kazancın çözünürlükten mi, kesilmiş
  eğitim metninden mi, döndürülmüş eğitim resimlerinden mi geldiği AYRILAMADI.
- **Kod (yerelde, COMMİTSİZ, Oracle'a GÖNDERİLMEDİ — kullanıcı şimdilik istemedi):** `trsm/ocr_postprocess.py`
  (`cut_repetition`), `trsm/mobile_api/ocr.py` (sonuçta `dongu_kesildi`), `tests/test_ocr_postprocess.py`,
  `tests/test_mobile_ocr.py` (2 yeni test), `spikes/modal_ocr/*` (betikler, defterler). OCR testleri geçti (35);
  Docker kapalıydı, **tam Python test paketi çalıştırılmadı.**
- **Dosyalar:** `~/trsm_kaggle_paket/{egitim,dogrulama,test}.jsonl` (kesilmiş metin; bayt 8583206 / – / 1157973),
  `test_duzeltilmis.jsonl` (126 elle düzeltilmiş sayfa; DOKUNMA), `duzeltme_secimi.txt`, `tahmin_egitimli_1280.jsonl`,
  ölçüm çıktıları `olcum_yon_once/`, `olcum_yon_sonra/`, `olcum_2b_1280/` (yalnız sayı). Yedek:
  `~/trsm_kaggle_paket_yedek_*` (kesmeden önceki jsonl'ler). `~/trsm_kaggle_paket.zip` ESKİ (kesmeden önce), kullanma.
- **Kaggle:** veri seti `trsm-kaggle-paket` Sürüm 3 (Private; yeni metin dosyaları kökte, eski kopya ve `images`
  `trsm_kaggle_paket/trsm_kaggle_paket/` altında; defterler en kısa yolu seçip bayt sayısını denetler). Defterler:
  `trsm-egitim-1280` (eğitim; **silme**), tahmin defteri `notebookc59ec7be52` (tahmin; çıktıyı indirmek için eklenen
  base64 indirme hücresiyle "Save Version" YAPMA, hücreyi sil). Kota: Kaggle'da "06:40 / 30 hrs" görünüyordu (bu
  hafta kullanılan sanılıyor); bugünkü eğitim + tahmin sonrası arttı, kontrol et.
- Yerel `kaggle_damitma.ipynb` (eğitim) gerçek HF `Dataset` kullanıyor; **Kaggle'daki Version #1 eski list kodudur.**
  Yeni kod yalnız 48 sayfalık denemede doğrulandı. Yeniden eğitim yapılırsa ilk iş `DENEME = True` ile denemek.
  Eğitim günlüğünde 165. ile 1.898. sn arası sessizlik, `list`'in dönüştürülmesinden olabilir (kanıtlanmadı).

## Yarınki görev planı (öneri sırası; her adımda kullanıcıdan onay al)

**0. Temizlik ve güvenlik kontrolü (5 dk)**
   - Kaggle'da açık oturum/çalışma var mı bak (kullanıcı: Active Events; tahmin defterinin interaktif oturumu kapatılmış mı).
   - Tahmin defterindeki indirme hücresini sil; hiçbir çıktıyı "Save Version" yapma.
   - `git status`: değişiklikler hâlâ commit'siz. Kullanıcı isterse commit hazırla (ona sor; `HANDOFF.md`/`AGENTS.md` git dışı).

**1. Tam test paketini çalıştır** (`docker compose up -d`, sonra `uv run pytest`). Dün yalnız OCR testleri çalıştı.
   Sonucu olduğu gibi raporla; başarısız varsa nedenini göster.

**2. Ayraçtan bağımsız tarih ölçütünü ekle** (`spikes/modal_ocr/olcum_degerlendir.py`): gün/ay/yıl eşleşirse doğru say.
   9B ve 2B kıyası klinik olarak daha anlamlı olur. Dün analizde 2B'nin tarih kaybının bir kısmının ayraç farkından
   (/ - .) geldiği görüldü (2B'de 15 sayfa, 9B'de 3). Eski ölçütü de koru (`--tarih-katı` gibi) ki sonuçlar karşılaştırılabilsin.

**3. Oracle'da 2B denemesi (karar gerektirir)**
   - Amaç: 9B sayfa başına ~8 dk (Oracle CPU). 2B (GGUF, Ollama) çok daha hızlı olabilir.
   - Önce: LoRA'yı birleştirip GGUF'a çevirme yolu (Kaggle'da `save_pretrained_merged` hücresi dün silindi; yeniden
     eklenmeli) ve Qwen3.5 görsel modelinin Ollama'da GGUF olarak çalışıp çalışmadığı ARAŞTIRILMALI. Bilinmiyor.
   - Kullanıcıya sor: Oracle'a kod göndermek ister mi? Dünkü "şimdilik gönderme" kararı geçerli, yeniden onay iste.
   - Gerçek sayfalar Oracle'a taşınmaz (etik/danışman onayı yok).

**4. Yan çevrilmiş 201 sayfa (yönü belirsiz kalan)** için ek yöntem: sayfayı 4 yönde 9B ile okutup form kelimelerine
   göre seç. Modal kredisi gerekir ($30 limit, Aralık kredisi; harcamadan önce kullanıcıyla kontrol et).

**5. Döndürmede kötüleşen 4 test sayfası:** nedeni bilinmiyor. Maskeli resme bakmak gerekir; **önce kullanıcıya sor.**

**6. Belgeler:** `HANDOFF.md` güncel (1.12 bölümleri eklendi). Bekleyen: danışman onayı kaydı (Betül karar verecek,
   henüz eklenmedi), `docs/proje_okuma_rehberi.md` ve `docs/danisman_mini_sunum.md` hâlâ SQLite diyor.

**7. İsteğe bağlı sonra:** anket kutuları için ayrı sınıflandırma, `sayfa_ocr` tablosu (OCR metinlerini veritabanına
   aktarma), 2B'yi daha çok epoch ile eğitme (öğretmen tavanı %43; tek başına tavanı yükseltmez, önce 2. maddedeki ölçütü gör).

## Bilinen açık sorular / riskler

- 2B'nin kazancının kaynağı (çözünürlük / kesilmiş metin / döndürülmüş resim / daha çok veri) ayrılamadı. Ayrıştırmak
  için ek eğitim gerekir (her biri Kaggle'da saatler sürer); yalnız gerekirse öner.
- 2B ilaç adı/doz yakalamada öğretmeni geçiyor: nedeni doğrulanmadı.
- 11 sayfa Modal'da okunamıyor (HTTP 500): bilerek bırakıldı, eksik sayfa listesi `ocr_sonuc.jsonl` ile
  `sayfa_listesi.jsonl` farkından çıkar.
- `cut_repetition` anket kutuları ("[ ] [ ] [ ]") gibi meşru tekrarları da keser. Ölçümde modeller kutuları yazmadığı
  için sorun görülmedi; sunucuda anket sayfaları okunurken izlenmeli.
- Eski sonuçlar (`ocr_sonuc.jsonl` içindeki 7.717 sayfa) kesilmeden kaydedildi; yalnız eğitim paketi ve ölçüm kesiliyor.
- Kaggle kotasının "kullanılan mı kalan mı" olduğu kesin değil (06:40 / 30 hrs).

## Hızlı başlangıç komutları

```bash
cd ~/TRSM_Bitirme
git status --short
docker compose up -d && uv run pytest -q                       # tam test paketi
uv run python spikes/modal_ocr/olcum_degerlendir.py --dongu-kes \
  --cikis ~/trsm_kaggle_paket/olcum_2b_1280 \
  --model 2b_1280=~/trsm_kaggle_paket/tahmin_egitimli_1280.jsonl   # ölçüm (yalnız sayı yazar)
```
