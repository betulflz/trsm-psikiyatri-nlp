import type { Rol } from '@/lib/roleTabs';
import type { Highlight } from '@/lib/ocrSegments';

export type Kullanici = { id: number; kullanici_adi: string; ad_soyad: string; rol: Rol; google_bagli: boolean; google_eposta?: string | null; durum?: 'aktif' | 'bekliyor' | 'reddedildi' | 'kapali'; rol_talebi?: string | null; olusturma_zamani?: string; randevu_adi?: string | null };
export type GirisYaniti = { token: string; kullanici: Kullanici };

export type Ozet = {
  toplam_dosya: number;
  toplam_not: number;
  ilacli_not: number;
  yillik_not: { yil: number; sayi: number }[];
  cinsiyet: { erkek: number; kadin: number; bilinmiyor: number };
  en_sik_ilaclar: { ilac: string; sayi: number }[];
  okunmamis_rapor: number;
};

export type HastaOzeti = {
  id: number;
  ad: string;
  cinsiyet: string | null;
  yas: number | null;
  not_sayisi: number;
  son_ziyaret: string | null;
  yogunluk: number[];
  okunmamis: boolean;
};

export type HastaDetayi = {
  id: number;
  ad: string;
  cinsiyet: string | null;
  yas: number | null;
  dosya_no: string;
  tc_maskeli: string | null;
  not_sayisi: number;
  ilac_sayisi: number;
  ilk_kayit: string | null;
  son_kayit: string | null;
};

export type Not = {
  id: number;
  tarih: string | null;
  sayfa_no: number | null;
  metin: string;
  vurgular: Highlight[];
  ilaclar: { ad: string; doz: string | null; siklik: string | null }[];
  belirti_sayisi: number;
  gorsel_var: boolean;
};

export type NotSayfasi = { notlar: Not[]; sonraki: number | null };

export type SistemDurumu = {
  tablolar: Record<string, number>;
  db_boyutu_mb: number;
  semptom_indeksi: boolean;
  ollama: boolean;
};

export type TurOnerisi = { form_kodu: string; form_adi: string | null; kaynak: 'ocr_kod' | 'govde_kelime' | 'bulunamadi' };
export type RaporSonucu = {
  belge_id: number;
  form_kodu: string;
  form_adi: string | null;
  tablolar: Record<string, number>;
  ilaclar: string[];
  semptom_sayisi: number;
  kayit_oncesi_temizlenen: Record<string, number>;
  tekrar: boolean;
};
export type BekleyenSonuc = { durum: 'bekliyor'; bekleyen_id: number; doktor: string | null };
export type RaporKayitSonucu = RaporSonucu | BekleyenSonuc;
export type GonderilenRapor = { id: number; hasta_adi: string; form_kodu: string; durum: 'bekliyor' | 'onaylandi' | 'reddedildi'; gonderme_zamani: string };
export type BekleyenRapor = { id: number; hasta_id: number; hasta_adi: string; form_kodu: string; form_adi: string | null; rapor_tarihi: string; sayfa_sayisi: number; sayfalar: string[]; onerilen_form_kodu: string | null; durum: string; gonderen?: string; gonderme_zamani?: string };
export type BelgeOzeti = {
  id: number;
  form_kodu: string | null;
  form_adi: string;
  tarih: string | null;
  sayfa_sayisi: number;
  kaynak: 'excel' | 'mobil';
};
export type BelgeDetayi = {
  id: number;
  hasta_id: number;
  form_kodu: string | null;
  form_adi: string;
  tarih: string | null;
  kaynak: 'excel' | 'mobil';
  sayfalar: { sayfa_no: number; metin: string }[];
};
