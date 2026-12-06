# CLAUDE.md

Bu projede çalışmaya başlamadan önce aşağıdaki iki dosyayı okuyun:

- @AGENTS.md — sunucu, erişim, şifreler, servisler ve çalışma kuralları (git'e eklenmez)
- @HANDOFF.md — en son nerede kalındı, açık konular, sıradaki adımlar

Gizlilik kuralı: gerçek hasta verisi (yereldeki `*.db`, `data/symptom_index.npz`, `spikes/**/cikti/`, hasta PDF'leri) okunmaz ve ekrana yazdırılmaz.

**İstisna (5.12.2026, proje sahibi onayı; danışman izni proje sahibinin aktarımı):** yalnızca *maskelenmiş* sayfa görüntüleri (`~/trsm_kaggle_paket/images/`, `~/trsm_toplu_ocr/sayfalar/`) OCR etiketleme için okunabilir. Metin sohbete/ekrana dökülmez, yalnız dosyaya yazılır (`~/trsm_claude_ocr/`); raporlarda yalnız sayılar. Asıl PDF'ler, maskesiz görüntüler, veritabanı ve `symptom_index.npz` yine yasak. Ayrıntı: AGENTS.md §1.
