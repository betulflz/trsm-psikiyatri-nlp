import { formatDate, formatNumber, initials } from '../format';

it('tarih', () => {
  expect(formatDate('2025-09-03')).toBe('3 Eyl 2025');
  expect(formatDate(null)).toBe('Tarihsiz');
  expect(formatDate('bozuk')).toBe('Tarihsiz');
});

it('sayı binlik ayracı', () => {
  expect(formatNumber(41676)).toBe('41.676');
  expect(formatNumber(434)).toBe('434');
});

it('baş harfler', () => {
  expect(initials('Ayşe Kaya')).toBe('AK');
  expect(initials('ismail ışık')).toBe('İI');
  expect(initials('Demo')).toBe('D');
  expect(initials('')).toBe('?');
});

import { formatDateTime } from '../format';

describe('formatDateTime (Türkiye saati)', () => {
  it('UTC zamanı Türkiye saatine (+03:00) çevirir', () => {
    expect(formatDateTime('2026-12-03T12:25:10+00:00')).toBe('3 Ara 15:25');
  });
  it('saat dilimi ofsetli zamanı da doğru çevirir', () => {
    expect(formatDateTime('2026-12-03T15:25:10+03:00')).toBe('3 Ara 15:25');
  });
  it('gün atlamasını doğru yapar', () => {
    expect(formatDateTime('2026-12-31T22:30:00+00:00')).toBe('1 Oca 01:30');
  });
  it('boş ya da bozuk değerde boş metin döner', () => {
    expect(formatDateTime(null)).toBe('');
    expect(formatDateTime(undefined)).toBe('');
    expect(formatDateTime('bozuk')).toBe('');
  });
});
