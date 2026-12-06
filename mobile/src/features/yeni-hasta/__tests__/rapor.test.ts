import { buildReportBody, FORM_TURLERI, newRequestId, turBasligi } from '../rapor';

it('form türleri sunucudaki form_turu ile aynı, sonda Diğer belge', () => {
  expect(FORM_TURLERI).toHaveLength(11);
  expect(FORM_TURLERI[0]).toEqual({ kod: 'RH.FR.001', ad: 'Bakım Planı – Değerlendirme' });
  expect(FORM_TURLERI[FORM_TURLERI.length - 1]).toEqual({ kod: 'DIGER', ad: 'Diğer belge' });
});

it('istek kimliği her seferinde farklı ve sunucunun kabul ettiği biçimde', () => {
  const a = newRequestId();
  const b = newRequestId();
  expect(a).not.toEqual(b);
  expect(a).toMatch(/^[A-Za-z0-9-]{8,64}$/);
});

it('tür başlığı: kod — ad; Diğer belgede yalnız ad', () => {
  expect(turBasligi('RH.FR.005', 'Hasta Takip Formu')).toBe('RH.FR.005 — Hasta Takip Formu');
  expect(turBasligi('DIGER', 'Diğer belge')).toBe('Diğer belge');
});

it('kayıt gövdesi sunucunun alan adlarıyla', () => {
  expect(buildReportBody({ hastaId: 7, formKodu: 'RH.FR.004', onerilen: 'RH.FR.001', raporTarihi: '2026-11-11', sayfalar: ['a'], istekKimligi: 'istek-0001' }))
    .toEqual({ hasta_id: 7, form_kodu: 'RH.FR.004', onerilen_form_kodu: 'RH.FR.001', rapor_tarihi: '2026-11-11', sayfalar: ['a'], istek_kimligi: 'istek-0001', kimlik_onayi: true });
});
