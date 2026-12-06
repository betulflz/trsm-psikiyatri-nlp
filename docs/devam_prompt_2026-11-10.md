# Devam promptu — 10.11.2026 (tür bazlı şema, uygulama aşaması)

Yeni oturuma aşağıdaki bloğu yapıştırın.

```
Önce CLAUDE.md'yi, AGENTS.md'yi ve HANDOFF.md'yi oku (gizlilik kuralı geçerli: gerçek hasta verisini okuma, yazdırma).

Sonra şu iki belgeyi oku:
- docs/superpowers/specs/2026-11-09-tur-bazli-sema-ocr-design.md (onaylı tasarım)
- docs/superpowers/plans/2026-11-10-tur-bazli-sema.md (onaylı uygulama planı, 8 görev)

Görev: planı DOĞRUDAN uygula (superpowers:executing-plans; alt ajan kullanma, sonda tek bağımsız
gözden geçirme yeterli). Task 1'den başla, her görevde önce testi yaz, FAIL gör, sonra uygula, PASS gör, commit at.
Her görev sonunda `uv run pytest -q` ile tüm testlerin geçtiğini doğrula (yerelde `docker compose up -d` gerekir).
Commit mesajlarını Türkçe, "feat:/docs:" önekli yaz.

Bağlam (kısa):
- Proje sahibi Betül Filiz. Karar: YENİ OCR YOK. Mevcut OCR Excel'i (~/Excel_Toplu/TRSM_Tum_Raporlar_Birlesik.xlsx,
  41.676 satır, sütunlar Dosya/Sayfa/Tarih/Müdahale/Sonuç) sayfa türü eşlemesiyle birleştirilip yeni, tür bazlı
  bir veritabanına (trsm_v2) sıfırdan yüklenecek. Eski veritabanı yedeklenir, silinmez.
- Sayfa türü eşlemesi hazır: data/sayfa_basliklari.csv (7.732 sayfa, sütunlar kod,yol,sayfa; git dışı; İÇİNİ OKUMA,
  yol içerir). Vision başlık aracı ve ön çalışma betikleri tools/form_turu/ altında (baslik.swift, alan_envanteri.py,
  birlesik_tur.py); henüz commit edilmedi, Task 2'de commit edilecek.
- PDF'ler: ~/TRSM:MUGLA ve ~/TRSM-devamı (551 PDF, 7.732 sayfa). Excel'deki Dosya değerleri PDF adlarıyla birebir eşleşiyor.
- Ön ölçümler (toplu sayı): sayfa türü kaynağı vision_baslik 5.700, önceki_sayfa 1.619, excel_kod 155, belirsiz 258.
  Tür dağılımı: 005=3.309, 001=1.469, 002=1.085, 004=1.015, 003=299, 006=204, 009=53, 010=36.
- Bu makine: Apple M1, 8 GB, internet ~47 KB/sn (büyük paket indirme; pymupdf KULLANMA). PDF işleri için macOS Swift (PDFKit/Vision).
- Qwen/Vision ile OCR yapılmayacak; ayrıca sunucudaki 9B de kapsam dışı.

Gizlilik kuralları (planın Global Constraints bölümünde de var):
- Gerçek Excel, PDF, data/*.csv, *.db içeriğini açma; betikler yalnızca TOPLU SAYI yazdırsın (PDF yolu/adı, hücre metni, hasta adı yok).
- Testler yalnızca sahte verilerle yazılır.
- docs/devam_prompt_2026-08-31.md gerçek bir hasta adı içeriyor: OKUMA. (Ayrı bir temizlik işi; bu görevin parçası değil.)

Task 8 (gerçek veriyle kurulum) sırasında proje sahibinden istenecekler:
- Elle doğrulanmış demografi Excel'inin yolu (dosya_adi, dogum_tarihi, cinsiyet başlıklı); yoksa o adım atlanır.
- ~/Desktop/sayfa_turu_kontrol.csv dosyasındaki dogru_mu sütununu doldurup doğru/yanlış sayısını söylemesi (hata > %10 ise kurala gövde kelime kontrolü eklenir).
- DATABASE_URL'i trsm_v2'ye çevirme onayı.
Bunlara gelince dur ve sor; kendin atlama.
```

## Proje sahibi için notlar
- Masaüstündeki `vision_deneme.txt` ve `vision_deneme_elyazisi.txt` dosyalarında hasta bilgisi olabilir, işiniz bitince silin.
- Tasarım belgesi, plan ve bu dosya henüz commit edilmedi. Commit etmek isterseniz yeni oturumda söyleyin.
