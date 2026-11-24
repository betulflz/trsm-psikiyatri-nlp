import { canViewPatients, homeTab, tabsForRole } from '../roleTabs';

it('rol → sekmeler (spec §3)', () => {
  expect(tabsForRole('doktor')).toEqual(['ozet', 'dosyalar', 'gelen', 'yeni', 'ayarlar']);
  expect(tabsForRole('hemsire')).toEqual(['yeni', 'gonderilenler', 'ayarlar']);
  expect(tabsForRole('admin')).toEqual(['sistem', 'kullanicilar', 'randevu', 'ayarlar']);
});

it('ana sekme ve hasta erişimi', () => {
  expect(homeTab('doktor')).toBe('ozet');
  expect(homeTab('admin')).toBe('sistem');
  expect(canViewPatients('hemsire')).toBe(false);
  expect(canViewPatients('admin')).toBe(false);
});
