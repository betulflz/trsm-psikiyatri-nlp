"""Günlük randevu listesi okuyucusu (Excel / CSV).

Hastane dışa aktarımının biçimi bilinmediği için esnek kurulmuştur: başlık satırını
kendisi bulur, başlıkları eş anlamlı listesiyle tanır. Yalnız ad, doğum tarihi, doktor
ve randevu günü okunur; TC, telefon gibi diğer sütunların değerleri hiçbir nesnede tutulmaz.
Veritabanına dokunmaz.
"""
import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from trsm.mobile_api.patients import _fold_name

MAX_BYTES = 5 * 1024 * 1024
MAX_DATA_ROWS = 5000
MAX_RAW_ROWS = 20_000
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_ZIP_MEMBERS = 200
HEADER_SCAN_ROWS = 15
_EXCEL_EPOCH = date(1899, 12, 30)
_ASCII = str.maketrans("ğöüşç", "gousc")

# Katlanmış (fold_header) biçimde; bir başlık hücresi bunlardan birine TAM eşitse eşlenir.
HEADER_SYNONYMS = {
    "ad_soyad": ("hasta adi soyadi", "hasta ad soyad", "adi soyadi", "ad soyad", "hasta adi", "hasta",
                 "hasta ismi", "isim soyisim"),
    "ad": ("adi", "ad", "isim"),
    "soyad": ("soyadi", "soyad", "soyisim"),
    "doktor": ("hekim", "hekim adi", "hekim adi soyadi", "doktor", "doktor adi", "sorumlu hekim",
               "randevu hekimi", "uzman", "klinisyen"),
    "dogum_tarihi": ("dogum tarihi", "d tarihi", "dogum t", "d tarih", "dogum"),
    "tarih": ("randevu tarihi", "randevu zamani", "randevu", "tarih", "tarih saat", "gun"),
    "iptal": ("durum", "randevu durumu", "iptal"),
}
_TITLES = re.compile(r"\b(?:prof dr|doc dr|dr ogr uyesi|uzm dr|op dr|dr|psk)\b")
_DATE_TIME = r"(?:[ T]+\d{1,2}:\d{2}(?::\d{2})?)?"
_DMY = re.compile(rf"(\d{{1,2}})[./-](\d{{1,2}})[./-](\d{{4}}){_DATE_TIME}")
_YMD = re.compile(rf"(\d{{4}})-(\d{{1,2}})-(\d{{1,2}}){_DATE_TIME}")


class AppointmentFileError(Exception):
    """`adaylar` yalnız tanınan başlık etiketleridir, `eksik` bulunamayan zorunlu alanlar; ham hücre değeri taşımaz."""

    def __init__(self, code, message, adaylar=None, eksik=None):
        super().__init__(message)
        self.code = code
        self.adaylar = adaylar or []
        self.eksik = eksik or []


@dataclass(frozen=True)
class AppointmentRow:
    ad_soyad_katli: str
    dogum_tarihi: date | None
    doktor_katli: str
    tarih: date | None


@dataclass
class ParseResult:
    rows: list = field(default_factory=list)
    bulunan_sutunlar: dict = field(default_factory=dict)
    bos_satir: int = 0
    hatali_tarih: int = 0
    iptal: int = 0


def _ascii_fold(value):
    return _fold_name(value).translate(_ASCII)


def fold_header(value):
    return _ascii_fold(re.sub(r"[.:\-_/]", " ", str(value)))


def fold_doctor_name(value):
    folded = _TITLES.sub(" ", _ascii_fold(re.sub(r"[.,]", " ", str(value))))
    return " ".join(folded.split())


def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _EXCEL_EPOCH + timedelta(days=int(value)) if 1 <= value < 80_000 else None
    if not isinstance(value, str):
        return None
    text = value.strip()
    try:
        if match := _YMD.fullmatch(text):
            year, month, day = (int(g) for g in match.groups())
        elif match := _DMY.fullmatch(text):
            day, month, year = (int(g) for g in match.groups())
        else:
            return None
        return date(year, month, day)
    except ValueError:
        return None


def _read_csv_rows(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1254", errors="replace")
    head = "\n".join(text.splitlines()[:HEADER_SCAN_ROWS])
    delimiter = max((";", ",", "\t"), key=head.count)
    if not head.count(delimiter):
        delimiter = ";"
    rows = []
    try:
        for row in csv.reader(io.StringIO(text), delimiter=delimiter):
            rows.append(row)
            if len(rows) > MAX_RAW_ROWS:
                raise AppointmentFileError("dosya_buyuk", f"Dosya en fazla {MAX_DATA_ROWS} satır olabilir.")
    except csv.Error as exc:
        raise AppointmentFileError("dosya_gecersiz", "CSV dosyası okunamadı.") from exc
    return rows


def _check_zip(data):
    """Sıkıştırılmış boyut sınırı zip bombasını durdurmaz; açılmış boyutu ve üye sayısını denetler."""
    try:
        members = zipfile.ZipFile(io.BytesIO(data)).infolist()
    except zipfile.BadZipFile as exc:
        raise AppointmentFileError("dosya_gecersiz", "Excel dosyası okunamadı.") from exc
    if len(members) > MAX_ZIP_MEMBERS or sum(m.file_size for m in members) > MAX_UNCOMPRESSED_BYTES:
        raise AppointmentFileError("dosya_buyuk", "Excel dosyası çok büyük.")


def _read_xlsx_rows(data):
    from openpyxl import load_workbook

    _check_zip(data)
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows = []
        for row in workbook.worksheets[0].iter_rows(values_only=True):
            rows.append(list(row))
            if len(rows) > MAX_RAW_ROWS:
                break
        return rows
    except Exception as exc:  # bozuk zip, desteklenmeyen biçim
        raise AppointmentFileError("dosya_gecersiz", "Excel dosyası okunamadı.") from exc


def _cell(row, index):
    if index is None or index >= len(row) or row[index] is None:
        return None
    return row[index]


def _text(value):
    return "" if value is None else str(value).strip()


def _find_header(rows):
    best_labels, best_missing = [], ["ad_soyad", "doktor"]
    for position, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        mapping, labels = {}, {}
        for column, value in enumerate(row):
            if value is None or not _text(value):
                continue
            folded = fold_header(value)
            for name, synonyms in HEADER_SYNONYMS.items():
                if folded in synonyms and name not in mapping:
                    mapping[name] = column
                    labels[name] = _text(value)
                    break
        has_name = "ad_soyad" in mapping or ("ad" in mapping and "soyad" in mapping)
        if "doktor" in mapping and has_name:
            return position, mapping, labels
        if len(labels) > len(best_labels):
            best_labels = list(labels.values())
            best_missing = [n for n, ok in (("ad_soyad", has_name), ("doktor", "doktor" in mapping)) if not ok]
    raise AppointmentFileError(
        "baslik_bulunamadi", "Hasta adı ve doktor sütunu bulunamadı. Şablon dosyasını kullanın.",
        best_labels, best_missing,
    )


def parse_appointment_file(data, filename):
    name = (filename or "").lower()
    if len(data) > MAX_BYTES:
        raise AppointmentFileError("dosya_buyuk", "Dosya en fazla 5 MB olabilir.")
    if name.endswith(".xlsx"):
        rows = _read_xlsx_rows(data)
    elif name.endswith((".csv", ".txt")):
        rows = _read_csv_rows(data)
    else:
        raise AppointmentFileError("dosya_gecersiz", "Yalnız .xlsx ve .csv dosyaları kabul edilir.")
    if len(rows) > MAX_RAW_ROWS:
        raise AppointmentFileError("dosya_buyuk", f"Dosya en fazla {MAX_DATA_ROWS} satır olabilir.")
    position, mapping, labels = _find_header(rows)
    first_name = mapping.get("ad") if "ad" in mapping else mapping.get("ad_soyad")
    surname = mapping.get("soyad")
    # Yalnız eşlenen sütunların başlıkları döner; başka sütunun değeri okunmaz.
    result = ParseResult(bulunan_sutunlar=dict(labels))
    data_rows = [r for r in rows[position + 1:] if any(_text(v) for v in r)]
    if len(data_rows) > MAX_DATA_ROWS:
        raise AppointmentFileError("dosya_buyuk", f"Dosya en fazla {MAX_DATA_ROWS} satır olabilir.")
    for row in data_rows:
        status = _ascii_fold(_text(_cell(row, mapping.get("iptal"))))
        if "iptal" in status or "gelmedi" in status:
            result.iptal += 1
            continue
        full_name = " ".join(filter(None, (_text(_cell(row, first_name)), _text(_cell(row, surname)))))
        doctor = fold_doctor_name(_text(_cell(row, mapping["doktor"])))
        if not full_name or not doctor:
            result.bos_satir += 1
            continue
        day = None
        raw_day = _cell(row, mapping.get("tarih"))
        if "tarih" in mapping and _text(raw_day):
            day = parse_date(raw_day)
            if day is None:
                result.hatali_tarih += 1
                continue
        result.rows.append(AppointmentRow(
            ad_soyad_katli=_fold_name(full_name),
            dogum_tarihi=parse_date(_cell(row, mapping.get("dogum_tarihi"))),
            doktor_katli=doctor,
            tarih=day,
        ))
    return result


_TEMPLATE_HEADER = ["Randevu Tarihi", "Hasta Adı Soyadı", "Doğum Tarihi", "Hekim"]
_TEMPLATE_ROWS = [
    ["24.11.2026 09:00", "Deneme Örnekoğlu", "01.02.1980", "Uzm. Dr. Demo Doktor"],
    ["24.11.2026 09:30", "Test Kişioğlu", "15.06.1975", "Uzm. Dr. Demo Doktor"],
    ["24.11.2026 10:00", "Örnek Sahteoğlu", "30.09.1990", "Uzm. Dr. Demo Doktor"],
]


def template_csv():
    lines = [";".join(_TEMPLATE_HEADER)] + [";".join(row) for row in _TEMPLATE_ROWS]
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def template_xlsx():
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(_TEMPLATE_HEADER)
    for row in _TEMPLATE_ROWS:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
