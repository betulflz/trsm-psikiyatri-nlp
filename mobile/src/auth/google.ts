import * as Linking from 'expo-linking';
import * as WebBrowser from 'expo-web-browser';
import type { ApiClient } from '@/api/client';
import type { GirisYaniti, Kullanici } from '@/api/types';

WebBrowser.maybeCompleteAuthSession();

export type SunucuSonucu =
  | 'tamam'
  | 'kayitli_degil'
  | 'bekliyor'
  | 'reddedildi'
  | 'kapali'
  | 'kayit_alindi'
  | 'zaten_kayitli'
  | 'baglanacak'
  | 'baska_hesapta'
  | 'alan_izinsiz'
  | 'iptal'
  | 'hata';
/** Sunucunun döndürdüklerine uygulamanın bağlamayı tamamladığını gösteren 'baglandi' eklenir. */
export type GoogleSonuc = SunucuSonucu | 'baglandi';

const SONUCLAR: readonly SunucuSonucu[] = [
  'tamam', 'kayitli_degil', 'bekliyor', 'reddedildi', 'kapali', 'kayit_alindi', 'zaten_kayitli', 'baglanacak', 'baska_hesapta', 'alan_izinsiz', 'iptal', 'hata',
];
const KODLU: readonly SunucuSonucu[] = ['tamam', 'baglanacak'];

export type GoogleAmac = 'giris' | 'kayit' | 'bagla';
export type GoogleEkstra = { ad_soyad?: string; rol_talebi?: 'doktor' | 'hemsire' };
export type GoogleAkisSonucu = { sonuc: SunucuSonucu; kod?: string; istemciGizli?: string };

/** Sunucunun uygulamaya döndürdüğü adresten sonucu (ve varsa tek kullanımlık kodu) okur. */
export function parseGoogleReturn(url: string): { sonuc: SunucuSonucu; kod?: string } {
  const query = url.split('#')[0].split('?')[1];
  if (!query) return { sonuc: 'hata' };
  const params = new URLSearchParams(query);
  const sonuc = params.get('sonuc') as SunucuSonucu | null;
  if (!sonuc || !SONUCLAR.includes(sonuc)) return { sonuc: 'hata' };
  const kod = params.get('kod') || undefined;
  if (KODLU.includes(sonuc)) return kod ? { sonuc, kod } : { sonuc: 'hata' };
  return { sonuc };
}

type Deps = { openAuthSession?: typeof WebBrowser.openAuthSessionAsync; returnUrl?: string };

/** Google akışını başlatır, tarayıcıyı açar ve sonucu döner. Kodu bozdurmak çağıranın işidir. */
export async function runGoogleFlow(
  client: Pick<ApiClient, 'post'>,
  amac: GoogleAmac,
  ekstra?: GoogleEkstra,
  deps: Deps = {},
): Promise<GoogleAkisSonucu> {
  const returnUrl = deps.returnUrl ?? Linking.createURL('google');
  const started = await client.post<{ url: string; istemci_gizli: string }>('/api/m/google/baslat', {
    amac,
    geri_donus: returnUrl,
    ...(ekstra ?? {}),
  });
  const open = deps.openAuthSession ?? WebBrowser.openAuthSessionAsync;
  const result = await open(started.url, returnUrl);
  if (result.type !== 'success' || !('url' in result) || !result.url) return { sonuc: 'iptal' };
  const parsed = parseGoogleReturn(result.url);
  return { ...parsed, istemciGizli: started.istemci_gizli };
}

/** `tamam` sonucundaki tek kullanımlık kodu oturum jetonuyla değiştirir. */
export function redeemGoogleLogin(client: Pick<ApiClient, 'post'>, kod: string, istemciGizli: string): Promise<GirisYaniti> {
  return client.post<GirisYaniti>('/api/m/google/degistir', { kod, istemci_gizli: istemciGizli });
}

/** `baglanacak` kodunu, geçerli oturumla birlikte bozdurarak Google'ı hesaba bağlar. */
export async function redeemGoogleLink(client: Pick<ApiClient, 'post'>, kod: string, istemciGizli: string): Promise<Kullanici> {
  const result = await client.post<{ baglandi?: boolean; kullanici: Kullanici }>('/api/m/google/degistir', { kod, istemci_gizli: istemciGizli });
  if (result.baglandi !== true) throw new Error('Google bağlama tamamlanamadı.');
  return result.kullanici;
}
