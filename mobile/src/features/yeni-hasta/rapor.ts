import type { TurOnerisi } from '@/api/types';

// Sunucudaki `form_turu` tablosuyla aynı sıra ve adlar (trsm/schema.sql); sonda "Diğer belge".
export const FORM_TURLERI: { kod: string; ad: string }[] = [
  { kod: 'RH.FR.001', ad: 'Bakım Planı – Değerlendirme' },
  { kod: 'RH.FR.002', ad: 'Hasta Bilgi Formu' },
  { kod: 'RH.FR.003', ad: 'Kilo Takip' },
  { kod: 'RH.FR.004', ad: 'Risk Değerlendirme ve Yönetim Planı' },
  { kod: 'RH.FR.005', ad: 'Hasta Takip Formu' },
  { kod: 'RH.FR.006', ad: 'Ev Ziyareti' },
  { kod: 'RH.FR.008', ad: 'bilinmiyor' },
  { kod: 'RH.FR.009', ad: 'bilinmiyor' },
  { kod: 'RH.FR.010', ad: 'Psikoeğitim Katılım' },
  { kod: 'F-TRSM-07', ad: 'Gezici Ekip (2011)' },
  { kod: 'DIGER', ad: 'Diğer belge' },
];

export const KAYNAK_ACIKLAMASI: Record<TurOnerisi['kaynak'], string> = {
  ocr_kod: 'başlıktan bulundu',
  govde_kelime: 'içerikten tahmin edildi',
  bulunamadi: 'tür bulunamadı',
};

export function turBasligi(kod: string | null, ad: string | null): string {
  if (!kod) return ad ?? 'Türü belirsiz';
  return kod === 'DIGER' ? ad ?? 'Diğer belge' : `${kod} — ${ad ?? ''}`.trim();
}

export function formAdi(kod: string): string {
  return FORM_TURLERI.find((f) => f.kod === kod)?.ad ?? kod;
}

// Tekrar korumasının anahtarı: her rapor için bir kez üretilir, yeniden denemelerde aynı kalır.
// Kimlik bilgisi taşımaz (rastgele onaltılık).
export function newRequestId(): string {
  const hex = (n: number) => Array.from({ length: n }, () => Math.floor(Math.random() * 16).toString(16)).join('');
  return `${hex(8)}-${hex(4)}-4${hex(3)}-${hex(4)}-${hex(12)}`;
}

export function buildReportBody(args: {
  hastaId: number; formKodu: string; onerilen: string | null; raporTarihi: string; sayfalar: string[]; istekKimligi: string;
}) {
  return {
    hasta_id: args.hastaId,
    form_kodu: args.formKodu,
    onerilen_form_kodu: args.onerilen,
    rapor_tarihi: args.raporTarihi,
    sayfalar: args.sayfalar,
    istek_kimligi: args.istekKimligi,
    kimlik_onayi: true,
  };
}
