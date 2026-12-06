"""Form türüne göre Excel satırlarını alanlara ayıran ayrıştırıcılar.

Kimlik bölümleri (ad, telefon, adres, TC) hiçbir zaman çıktıya alınmaz.
Emin olunmayan değer boş (`None`) kalır; ham satır her zaman ayrıca saklanır.
"""
import re
import unicodedata

from rapidfuzz import fuzz

from trsm.deidentification import _LABELS as _DEID_LABELS
from trsm.demographic_extraction import extract_birth_date, extract_gender

Row = tuple[str | None, str | None]


def normalize_label(text):
    """Basılı etiket karşılaştırması için metni büyük harfe ve sade biçime indirir.

    Türkçe büyük harf (i→İ, ı→I) uygulanır, sonra İ ve I tek harfe katlanır;
    böylece OCR'ın nokta farklılıkları etiket eşleşmesini bozmaz.
    """
    text = unicodedata.normalize("NFC", str(text or ""))
    text = text.replace("i", "İ").replace("ı", "I").upper().replace("İ", "I")
    text = re.sub(r"\d", "", text)
    text = re.sub(r"[^A-ZÇĞÖŞÜ:/ ]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


PRINTED_LABELS = frozenset(
    normalize_label(label)
    for label in (
        "RH FR", "RHLFR", "RH PR", "YAYIN TARIHI", "YAYIN TARIHI:", "YEYIN TARIHI",
        "REVIZYON TARIHI", "REVIZYON TARIHI:", "REVIZYON NO", "OKUNAMADI", "MÜDAHALE",
        "SONUÇ", "AMAÇ/HEDEF", "AMAC/HEDEF", "STRATEJI VEYA MÜDAHALELER", "MEVCUT DURUM",
        "DEĞERLENDIRME", "PSIKIYATRIK DEĞERLENDIRME",
    )
)


def is_printed_label(text):
    if text is None or not str(text).strip():
        return True
    return normalize_label(text) in PRINTED_LABELS


CARE_PLAN_HEADERS = {
    "MEVCUT DURUM": "mevcut_durum",
    "AMAÇ/HEDEF": "amac_hedef",
    "AMAC/HEDEF": "amac_hedef",
    "STRATEJI VEYA MÜDAHALELER": "strateji_mudahale",
    "SORUMLULUKLAR": "sorumluluk",
    "SONUÇ": "sonuc",
}
HOME_VISIT_HEADERS = {
    "HASTANIN ADI VE SOYADI": None,
    "İLETİŞİM TELEFONU": None,
    "ADRESI": None,
    "TARIH VE SAAT": "tarih",
    "HASTA DIŞINDA GÖRÜŞÜLEN": "gorusulen_kisi",
    "ZIYARETIN KAPSAMI": "kapsam",
    "BAKIM PLANI": "bakim_plani",
    "ÖNERI": "oneri",
}
PSYCHOEDUCATION_HEADERS = {
    "EĞITIM KONULARI": "egitim_konulari",
    "DEĞERLENDIRME": "degerlendirme",
}


# Hangi form olursa olsun kimlik bölümleri atılır (değer `None`); bir başlık haritası
# bunları unutsa da `split_sections` her zaman ekler.
IDENTITY_HEADERS = {
    "HASTANIN ADI VE SOYADI": None,
    "HASTANIN ADI": None,
    "HASTA ADI SOYADI": None,
    "HASTA ADI": None,
    "ISIM SOYISIM": None,
    "ISIM": None,
    "SOYADI": None,
    "ADI VE SOYADI": None,
    "ADI SOYADI": None,
    "AD SOYAD": None,
    "TC KIMLIK NO": None,
    "TC KIMLIK": None,
    "T C KIMLIK NO": None,
    "T C KIMLIK": None,
    "TC NO": None,
    "KIMLIK NO": None,
    "TELEFON": None,
    "ILETISIM TELEFONU": None,
    "EV TELEFONU": None,
    "CEP TELEFONU": None,
    "ADRES": None,
    "ADRESI": None,
    "PROTOKOL NO": None,
    "DOSYA NO": None,
    "E POSTA": None,
}


def _match_header(text, headers):
    """Hücre bir başlıkla başlıyorsa (alan, başlıktan sonraki özgün metin) döner.

    Başlık, kelime sınırında bitmelidir ("Telefonla arandı" TELEFON başlığı sayılmaz).
    """
    best = None
    normalized_text = normalize_label(text)
    for key, field in headers.items():
        if not normalized_text.startswith(key):
            continue
        if len(normalized_text) > len(key) and normalized_text[len(key)] not in " :/":
            continue
        if best is None or len(key) > len(best[0]):
            best = (key, field)
    if best is None:
        return None
    key, field = best
    for end in range(1, len(text) + 1):
        if normalize_label(text[:end]).startswith(key):
            return field, text[end:].lstrip(" :\t-")
    return field, ""


def _identity_label_regex():
    # deidentification etiket kayıt defteri tek kaynaktır; hücrenin TAMAMI bu etiketlerden
    # (arada "ve" olabilir) oluşuyorsa çıplak kimlik etiketidir.
    base = "|".join(f"(?:{pattern})" for pattern, _ in _DEID_LABELS)
    # "Hastanın yakını", "Ev adresi", "Cep telefonu": basit niteleyici + etiket de çıplak etikettir.
    one = rf"(?:(?:hasta(?:n[ıi]n)?|ev|i[şs]|cep)\s+)?(?:{base})[ıiuü]?"
    return re.compile(rf"{one}(?:\s+(?:ve\s+)?{one})*", re.IGNORECASE)


_IDENTITY_LABEL_RE = _identity_label_regex()


def is_identity_label(cell):
    """Hücre yalnızca bir kimlik etiketi mi ("Hasta adı soyadı", "GSM")? Klinik metin değil."""
    label = (cell or "").strip().rstrip(":=").strip()
    if not label or len(label) > 40 or re.search(r"[:=\d]", label):
        return False
    label = label.replace("İ", "i").replace("I", "ı")  # Türkçe büyük harf güvenli küçültme
    return _IDENTITY_LABEL_RE.fullmatch(label) is not None


def split_sections(rows, headers):
    """Satırları başlıklara göre alanlara böler; değeri `None` olan bölümler atılır."""
    normalized = {normalize_label(key): None for key in IDENTITY_HEADERS}
    normalized.update({normalize_label(key): field for key, field in headers.items()})
    sections = {}
    active = "ayristirilmamis"

    def add(field, value):
        value = value.strip()
        if field is not None and value:
            sections[field] = f"{sections[field]} {value}" if field in sections else value

    for row in rows:
        for cell in row:
            if cell is None or not str(cell).strip():
                continue
            cell = str(cell)
            matched = _match_header(cell, normalized)
            if matched is not None:
                active, rest = matched
                add(active, rest)
            elif is_identity_label(cell):
                active = None  # etiket ve ardından gelen değer atılır
            elif not is_printed_label(cell):
                add(active, cell)
    return sections


# kod -> (bölüm, basılı soru metni)
RISK_QUESTIONS = {
    "intihar_dusuncesi": ("intihar", "İNTİHAR DÜŞÜNCESİ VAR MI"),
    "intihar_arac_erisim": ("intihar", "İNTİHAR İÇİN KULLANILABİLECEK ARAÇLARA ERİŞİMİ VAR MI"),
    "kendine_zarar_plani": ("intihar", "KENDİNE ZARAR VERME PLANI YA DA NİYETİ VAR MI"),
    "caresiz_umutsuz": ("intihar", "KENDİSİNİ ÇARESİZ VEYA UMUTSUZ HİSSEDİYOR MU"),
    "siddet_sanrilari": ("baskalarina_zarar", "ŞİDDET İÇERİKLİ VE TELKİN EDİCİ SANRILARI VAR MI"),
    "ofke_kizginlik": ("baskalarina_zarar", "ÖFKE VE KIZGINLIK BELİRTİLERİ"),
    "zihni_siddet_dusunceleri": ("baskalarina_zarar", "ZİHNİ ŞİDDET İÇERİKLİ DÜŞÜNCELERLE DOLU MU"),
    "silaha_erisim": ("baskalarina_zarar", "SİLAHLARA ERİŞİMİ VAR MI"),
    "tetikleyen_etkenler": ("baskalarina_zarar", "KİŞİYİ TETİKLEDİĞİ BİLİNEN ETKENLER VAR MI"),
    "onceki_siddet": ("baskalarina_zarar", "DAHA ÖNCE ŞİDDET OLAYLARI VAR MI"),
    "tehlikeli_fevri_davranis": ("baskalarina_zarar", "DAHA ÖNCE TEHLİKELİ VE FEVRİ DAVRANIŞLARI OLMUŞ MU"),
    "onceki_silah_kullanimi": ("baskalarina_zarar", "DAHA ÖNCE SİLAH KULLANMIŞ MI"),
    "uygunsuz_cinsel_davranis": ("baskalarina_zarar", "CİNSEL OLARAK UYGUN OLMAYAN DAVRANIŞLAR"),
    "zarar_verecegine_dair_ifade": ("baskalarina_zarar", "BAŞKALARINA ZARAR VERECEĞİNE DAİR İFADE VAR MI"),
    "paranoyak_yanilgilar": ("baskalarina_zarar", "BAŞKALARIYLA İLGİLİ PARANOYAK YANILGILARI VAR MI"),
    "ilac_uyumsuzlugu": ("kendini_ihmal", "İLAÇLI TEDAVİYE UYMAMA"),
    "toplum_destegi_yoksunlugu": ("kendini_ihmal", "TOPLUM DESTEKLERİNDEN YOKSUNLUK"),
    "tedaviye_katilim_az": ("kendini_ihmal", "TEDAVİYE KATILIMI AZ MI"),
    "mali_sorunlar": ("kendini_ihmal", "MALİ SORUNLAR"),
    "kotu_beslenme": ("kendini_ihmal", "KÖTÜ BESLENME"),
    "bilissel_bozukluk": ("kendini_ihmal", "BİLİŞSEL BOZUKLUĞU VAR MI"),
    "beden_sagligi_zorluk": ("kendini_ihmal", "BEDEN SAĞLIĞINI İDARE ETMEDE ZORLUK ÇEKİYOR MU"),
    "agir_fiziksel_hastalik": ("kendini_ihmal", "AĞIR FİZİKSEL HASTALIK/ÖZÜR VAR MI"),
    "alkol_uyusturucu": ("kendini_ihmal", "ALKOL VEYA UYUŞTURUCU KULLANIMI VAR MI"),
    "onceki_istismar": ("istismar", "DAHA ÖNCE İSTİSMARA UĞRAMIŞ MI"),
    "onceki_ihmal": ("istismar", "DAHA ÖNCE İHMALE MARUZ KALMIŞ MI"),
    "onceki_suistimal": ("istismar", "DAHA ÖNCE BAŞKALARI TARAFINDAN SUİSTİMAL EDİLMİŞ Mİ"),
}

_RISK_MATCH_THRESHOLD = 85
_RISK_MATCH_MARGIN = 5
_NORMALIZED_RISK = {code: normalize_label(text) for code, (_, text) in RISK_QUESTIONS.items()}


def _match_risk_question(text):
    normalized = normalize_label(text)
    if not normalized:
        return None
    scores = sorted(
        ((fuzz.ratio(normalized, question), code) for code, question in _NORMALIZED_RISK.items()),
        reverse=True,
    )
    if not scores or scores[0][0] < _RISK_MATCH_THRESHOLD:
        return None
    # İki soru neredeyse eşit yakınsa tahmin etmek yerine eşleşme yapılmaz.
    if len(scores) > 1 and scores[1][0] >= _RISK_MATCH_THRESHOLD and (
        scores[0][0] - scores[1][0] < _RISK_MATCH_MARGIN
    ):
        return None
    return scores[0][1]


def parse_risk_rows(rows):
    """[(soru_kodu, 'EVET'|'HAYIR'|None)] döner; aynı soruda ilk cevaplı kayıt kalır."""
    answers = {}
    for sol, sag in rows:
        code = _match_risk_question(sol)
        if code is None:
            continue
        answer = normalize_label(sag)
        answer = answer if answer in ("EVET", "HAYIR") else None
        if code not in answers or (answers[code] is None and answer is not None):
            answers[code] = answer
    return list(answers.items())


_DATE_IN_TEXT = re.compile(r"\d{1,2}[./]\d{1,2}[./]\d{2,4}")
_RATIO_IN_TEXT = re.compile(r"\d+(?:[.,]\d+)?\s*/\s*\d+(?:[.,]\d+)?")  # tansiyon 120/80, kesirler
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def _numbers(*cells):
    values = []
    for cell in cells:
        if not cell:
            continue
        for token in _NUMBER.findall(_RATIO_IN_TEXT.sub(" ", _DATE_IN_TEXT.sub(" ", str(cell)))):
            values.append(float(token.replace(",", ".")))
    return values


def parse_weight_rows(rows, dates):
    """Geçerli boy (120–220 cm) ve kilo (30–250 kg) içeren satırları döner."""
    records = []
    for index, (sol, sag) in enumerate(rows):
        numbers = _numbers(sol, sag)
        boy_index = next((i for i, n in enumerate(numbers) if 120 <= n <= 220), None)
        boy = numbers[boy_index] if boy_index is not None else None
        kilo = next(
            (n for i, n in enumerate(numbers) if i != boy_index and 30 <= n <= 250), None
        )
        if boy is None and kilo is None:
            continue
        records.append({
            "tarih": dates[index] if index < len(dates) else None,
            "boy_cm": boy,
            "kilo_kg": kilo,
        })
    return records


def _turkish_pattern(label):
    return re.sub(r"[iıIİ]", "[iıIİ]", label)


_INFO_FIELDS = {
    "egitim": "Eğitim",
    "medeni_durum": "Medeni Durum",
    "meslek": "Meslek",
    "gelir": "Gelir",
    "barinma": "Barınma",
    "kimlerle_yasiyor": "Kimlerle",
    "oyku": "Öykü",
    "tani": "Tanı",
}
# Değeri bitiren, ama çıktıya alınmayan etiketler (kimlik dahil).
_STOP_LABELS = ("Cinsiyet", "Doğum", "TC", "Telefon", "Tel", "Cep", "Adres", "Adı", "Soyadı", "E-?posta")
_ALL_LABELS = [_turkish_pattern(label) for label in (*_INFO_FIELDS.values(), *_STOP_LABELS)]
_NEXT = r"(?=\s*(?:" + "|".join(_ALL_LABELS) + r")\b|$)"
_INFO_REGEX = {
    field: re.compile(
        rf"(?<!\w){_turkish_pattern(label)}[^:\n]{{0,15}}:\s*(.*?){_NEXT}", re.I | re.S
    )
    for field, label in _INFO_FIELDS.items()
}
_LONG_DIGITS = re.compile(r"\d{10,}")


def parse_patient_info(page_text):
    """002 sayfa metninden hasta bilgi alanlarını çıkarır; kimlik alanı yok."""
    text = page_text or ""
    info = {"cinsiyet": extract_gender(text), "dogum_tarihi": extract_birth_date(text)}
    for field, regex in _INFO_REGEX.items():
        match = regex.search(text)
        value = _LONG_DIGITS.sub("", match.group(1)).strip(" :-\n\t") if match else ""
        info[field] = value or None
    return info
