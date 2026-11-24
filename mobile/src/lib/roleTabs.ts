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

export function homeTab(rol: Rol): TabName {
  return TABS[rol][0];
}

export function canViewPatients(rol: Rol): boolean {
  return rol === 'doktor';
}
