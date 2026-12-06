"""OCR çıktısı son işleme: görsel-dil modelinin düştüğü tekrar döngüsünü keser.

Qwen bazen okuyamadığı yerde aynı kelimeyi ya da aynı kısa kelime öbeğini sayfa sonuna kadar tekrarlar.
Elle düzeltilmiş 125 test sayfasında bu kesme hatayı düşürdü ve hiçbir sayfayı kötüleştirmedi
(spikes/modal_ocr/olcum_degerlendir.py --dongu-kes).
"""
import re

_WORD = re.compile(r"\S+")


def cut_repetition(text, single=5, block=3, max_n=15):
    """Metnin içinde başlayan tekrar döngüsünü ilk kopyadan sonra keser.

    Aynı kelime ``single`` kez ya da aynı 2-``max_n`` kelimelik blok ``block`` kez art arda gelirse
    ilk kopya kalır, sonrası atılır. Döngü yoksa metin olduğu gibi (satır sonlarıyla) döner.
    Döngü varsa kalan kısım orijinal biçimiyle korunur.
    """
    spans = [m.span() for m in _WORD.finditer(text)]
    words = [text[a:b] for a, b in spans]
    total = len(words)
    for i in range(total):
        for n in range(1, max_n + 1):
            k = 1
            while i + (k + 1) * n <= total and words[i + k * n:i + (k + 1) * n] == words[i:i + n]:
                k += 1
            if (n == 1 and k >= single) or (n >= 2 and k >= block):
                return text[:spans[i + n - 1][1]]
    return text
