import { ALL_TABS, rolesForTab, type Rol, canViewPatients, homeTab, tabsForRole } from '../roleTabs';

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


describe('rolesForTab', () => {
  it('hemşire ve doktor "yeni" sekmesine girebilir (hemşire raporu buradan gönderir)', () => {
    expect(rolesForTab('yeni')).toEqual(['doktor', 'hemsire']);
  });

  it('yönetici sekmeleri yalnız admin içindir', () => {
    expect(rolesForTab('sistem')).toEqual(['admin']);
    expect(rolesForTab('kullanicilar')).toEqual(['admin']);
  });

  it('bir role sekme verildiyse o sekmenin kapısı o rolü içerir (sekme görünür ama "Erişim yok" olmasın)', () => {
    for (const rol of ['admin', 'doktor', 'hemsire'] as Rol[]) {
      for (const tab of tabsForRole(rol)) expect(rolesForTab(tab)).toContain(rol);
    }
  });

  it('hiçbir role verilmeyen sekme yoktur', () => {
    for (const tab of ALL_TABS) expect(rolesForTab(tab).length).toBeGreaterThan(0);
  });
});
