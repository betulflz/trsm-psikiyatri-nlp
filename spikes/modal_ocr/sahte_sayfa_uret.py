"""Modal OCR denemesi için SAHTE sayfa resimleri üretir (gerçek hasta verisi yok).

Her sayfanın doğru metni yanında .txt olarak yazılır; Qwen çıktısı bununla karşılaştırılır.
Basılı (Helvetica) ve el yazısına benzeyen (Bradley Hand, Chalkboard) yazı tipleri kullanılır;
taranmış görünsün diye hafif döndürme ve gürültü eklenir.

Kullanım (proje kökünde):  uv run python spikes/modal_ocr/sahte_sayfa_uret.py
"""
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CIKIS = Path(__file__).parent / "sahte_sayfalar"
UZUN_KENAR = 1280  # mobil OCR'daki varsayılan TRSM_OCR_MAX_SIDE

FONTLAR = {
    "basili": ("/System/Library/Fonts/Helvetica.ttc", 0, 30),
    "elyazisi1": ("/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf", 0, 34),
    "elyazisi2": ("/System/Library/Fonts/Supplemental/Chalkboard.ttc", 0, 30),
}

SAYFALAR = [
    ("basili", [
        "RH.FR.004 POLİKLİNİK MUAYENE FORMU",
        "Adı Soyadı: Deneme Hastası Bir",
        "T.C. Kimlik No: 00000000001",
        "Muayene Tarihi: 12.03.2024",
        "Şikayet: Uykuya dalmakta güçlük, isteksizlik,",
        "iştahsızlık ve sabahları erken uyanma.",
        "Muayene: Bilinç açık, koopere, duygudurum çökkün.",
        "Tanı: Depresif epizod",
        "Tedavi: Lustral 50 mg 1x1, Ketya 25 mg 0-0-1",
        "Kontrol: 1 ay sonra",
    ]),
    ("basili", [
        "KONTROL MUAYENESİ",
        "Tarih: 05.06.2024",
        "Hasta ilaçlarını düzenli kullandığını belirtiyor.",
        "Uykusu düzelmiş, kaygı yakınmaları azalmış.",
        "Ara ara çarpıntı ve baş ağrısı tarif ediyor.",
        "Lustral 100 mg 1x1 olarak devam edildi.",
        "Xanax 0,5 mg gerektiğinde 1x1 eklendi.",
        "Kilo: 68 kg  Boy: 165 cm",
        "Kontrol: 2 ay sonra",
    ]),
    ("basili", [
        "EPİKRİZ",
        "Yatış Tarihi: 01.02.2023   Çıkış Tarihi: 20.02.2023",
        "Hasta servise ajitasyon ve uykusuzluk ile yatırıldı.",
        "Yatışında işitsel varsanıları ve kötülük görme",
        "düşünceleri mevcuttu. Risperdal 2 mg 2x1 başlandı,",
        "doz 3 mg 2x1'e çıkıldı. Akineton 2 mg 1x1 eklendi.",
        "Taburculukta psikotik belirtileri gerilemişti.",
        "Öneriler: Poliklinik kontrolü, ilaç uyumu takibi.",
    ]),
    ("elyazisi1", [
        "12.09.2024",
        "Huzursuzluk, sinirlilik, uykusuzluk.",
        "Konuşma hızlı, düşünce akışı artmış.",
        "Depakin Chrono 500 mg 2x1",
        "Zyprexa 10 mg 0-0-1",
        "Lityum düzeyi istendi.",
        "1 hafta sonra kontrol",
    ]),
    ("elyazisi2", [
        "03.10.2024",
        "Takıntılı düşünceler, sık el yıkama,",
        "kontrol etme davranışları var.",
        "Faverin 100 mg 1x1",
        "BDT önerildi.",
        "Kontrol 3 hafta",
    ]),
    ("elyazisi1", [
        "Adı Soyadı: Deneme Hastası Altı",
        "TC: 00000000006",
        "20.11.2024",
        "Kaygı, göğüste sıkışma, ölüm korkusu.",
        "Panik atak sıklığı haftada 2-3.",
        "Cipralex 10 mg 1x1",
        "Kontrol 1 ay",
    ]),
]


def sayfa_ciz(tur, satirlar, tohum):
    rnd = random.Random(tohum)
    yol, indeks, boyut = FONTLAR[tur]
    font = ImageFont.truetype(yol, boyut, index=indeks)
    resim = Image.new("RGB", (1240, 1754), (250, 248, 242))  # A4, ~150 dpi
    ciz = ImageDraw.Draw(resim)
    y = 120
    for satir in satirlar:
        x = 110 + rnd.randint(-6, 6)
        ciz.text((x, y), satir, font=font, fill=(25, 25, 60) if tur != "basili" else (20, 20, 20))
        y += int(boyut * 1.9) + rnd.randint(-3, 3)
    resim = resim.rotate(rnd.uniform(-1.2, 1.2), expand=False, fillcolor=(250, 248, 242))
    gurultu = Image.effect_noise(resim.size, 18).convert("RGB")
    resim = Image.blend(resim, gurultu, 0.06).filter(ImageFilter.GaussianBlur(0.4))
    resim.thumbnail((UZUN_KENAR, UZUN_KENAR))
    return resim


def main():
    CIKIS.mkdir(parents=True, exist_ok=True)
    for i, (tur, satirlar) in enumerate(SAYFALAR, start=1):
        ad = f"sayfa_{i:02d}_{tur}"
        sayfa_ciz(tur, satirlar, i).save(CIKIS / f"{ad}.jpg", quality=90)
        (CIKIS / f"{ad}.txt").write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    print(f"{len(SAYFALAR)} sahte sayfa -> {CIKIS}")


if __name__ == "__main__":
    main()
