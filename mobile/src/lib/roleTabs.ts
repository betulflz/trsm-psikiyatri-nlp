export type Rol = 'admin' | 'doktor' | 'hemsire';
export type TabName = 'ozet' | 'dosyalar' | 'gelen' | 'gonderilenler' | 'randevu' | 'yeni' | 'sistem' | 'kullanicilar' | 'ayarlar';

export const ALL_TABS: TabName[] = ['ozet', 'dosyalar', 'gelen', 'gonderilenler', 'randevu', 'yeni', 'sistem', 'kullanicilar', 'ayarlar'];

const TABS: Record<Rol, TabName[]> = {
  doktor: ['ozet', 'dosyalar', 'gelen', 'yeni', 'ayarlar'],
  hemsire: ['yeni', 'gonderilenler', 'ayarlar'],
  admin: ['sistem', 'kullanicilar', 'randevu', 'ayarlar'],
};

export const TAB_LABELS: Record<TabName, string> = {
  ozet: 'Özet',
  dosyalar: 'Dosyalar',
  gelen: 'Gelen',
  gonderilenler: 'Gönderilenler',
  randevu: 'Randevu',
  yeni: 'Yeni',
  sistem: 'Sistem',
  kullanicilar: 'Kullanıcılar',
  ayarlar: 'Ayarlar',
};

export function tabsForRole(rol: Rol): TabName[] {
  return TABS[rol];
}

/** Bir sekmenin kapısından geçebilecek roller: o sekmeyi görebilen her rol. Kapılar bundan türetilir ki sekme görünüp "Erişim yok" çıkmasın. */
export function rolesForTab(tab: TabName): Rol[] {
  return (Object.keys(TABS) as Rol[]).filter((rol) => TABS[rol].includes(tab)).sort();
}

export function homeTab(rol: Rol): TabName {
  return TABS[rol][0];
}

export function canViewPatients(rol: Rol): boolean {
  return rol === 'doktor';
}
