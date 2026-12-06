# Devam promptu — 27.11.2026 akşamı (toplu OCR + damıtma)

Önce `CLAUDE.md`, `AGENTS.md` ve `HANDOFF.md`'nin son bölümünü ("27.11.2026 — Gerçek arşivin toplu OCR'ı") oku.
GİZLİLİK: `~/trsm_toplu_ocr/` ve `~/trsm_kaggle_paket/` gerçek hasta verisi içerir. Resimleri, metinleri,
dosya adlarını okuma ve yazdırma; yalnız sayılara bak.

## Durum
- Arşiv: 551 PDF / 7.732 sayfa. Apple Vision ile yerelde maskelendi; 4 şüpheli sayfa gönderilmedi.
- Modal'da qwen3.5:9b ile **6.679 sayfa okundu, 1.049 kaldı** (`~/trsm_toplu_ocr/kalan_sayfalar.txt`),
  52 sayfa döngüde kaldı. Kasım kredisi ($30) bitti; **1 Aralık'ta** kalan sayfalar:
  `caffeinate -i modal run spikes/modal_ocr/toplu_ocr.py` (~20 dk, ~$5). Kullanım limiti $30, kart $0 kalmalı.
- Kaggle paketi hazır: `~/trsm_kaggle_paket.zip` (1,44 GB). Hastaya göre bölündü:
  eğitim 5.270 sayfa / 314 hasta, doğrulama 615 / 31, test 734 / 42. Metin temizliği: 1.736 etiketli alan,
  278 isim geçişi. Düzeltme için seçilen test sayfası: 126 (hasta başına en çok 3).
- Danışman izni: maskeli sayfalarla Modal'da OCR ve Kaggle'da eğitim.

## Sıradaki adımlar
1. **Düzeltme ekranı:** `uv run python spikes/modal_ocr/duzeltme_araci.py` komutunu çalıştır. Betül test sayfalarını
   düzeltecek (126 sayfa; isterse `--duzeltme` / hasta başı sınırı artırılabilir, ama paket yeniden
   üretilmeden önce `test_duzeltilmis.jsonl` yedeklenmeli; betik artık varsa silmeyi reddediyor).
   İlk birkaç sayfayı birlikte dene.
2. **Kaggle:** Betül'e adım adım anlat: zip'i **Private** veri seti olarak yükle (adı `trsm-kaggle-paket`);
   `spikes/modal_ocr/kaggle_damitma.ipynb`'yi içe aktar; Accelerator: GPU T4 x2, Internet: On;
   önce hücreleri tek tek çalıştırıp eğitim öncesi ölçümü gör, sonra "Save & Run All (Commit)".
   Defter Kaggle'da hiç denenmedi: Unsloth/Qwen3.5 sürüm hataları çıkabilir. Betül hata mesajını
   yapıştırır, düzeltirsin. Eğitim tahmini ~3–4 saat (2B).
3. 1 Aralık: kalan 1.049 sayfa + döngüdeki 52 sayfa → paketi güncelle (düzeltmeleri koruyarak) → gerekirse 2. eğitim.
4. Sonra: eğitilmiş modeli düzeltilmiş test sayfalarında ölç (öğretmen 9B ve 2B ile karşılaştır);
   GGUF/Ollama'ya dönüştürüp Oracle'da dene; OCR metinlerini veritabanına aktaran betik (`sayfa_ocr` tablosu).

Kullanıcı ile Türkçe, kısa ve net konuş.
