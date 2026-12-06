import { ApiError } from '@/api/errors';
import { parseGoogleReturn, runGoogleFlow } from '../google';

jest.mock('expo-web-browser', () => ({ openAuthSessionAsync: jest.fn(), maybeCompleteAuthSession: jest.fn() }));
jest.mock('expo-linking', () => ({ createURL: jest.fn((path: string) => `psikord://${path}`) }));

describe('parseGoogleReturn', () => {
  it.each(['tamam', 'kayitli_degil', 'bekliyor', 'reddedildi', 'kapali', 'kayit_alindi', 'zaten_kayitli', 'baglanacak', 'baska_hesapta', 'alan_izinsiz', 'iptal', 'hata'])(
    '%s sonucunu okur',
    (sonuc) => {
      const kod = sonuc === 'tamam' || sonuc === 'baglanacak' ? '&kod=k1' : '';
      expect(parseGoogleReturn(`psikord://google?sonuc=${sonuc}${kod}`).sonuc).toBe(sonuc);
    },
  );

  it('kodu alır', () => {
    expect(parseGoogleReturn('psikord://google?sonuc=tamam&kod=abc123')).toEqual({ sonuc: 'tamam', kod: 'abc123' });
    expect(parseGoogleReturn('exp://192.168.1.5:8081/--/google?sonuc=baglanacak&kod=k%2D1')).toEqual({ sonuc: 'baglanacak', kod: 'k-1' });
  });

  it.each(['', 'bozuk', 'psikord://google', 'psikord://google?sonuc=bilinmeyen', 'psikord://google?sonuc='])('%j için hata döner', (url) => {
    expect(parseGoogleReturn(url)).toEqual({ sonuc: 'hata' });
  });

  it('tamam sonucu kod olmadan hata sayılır', () => {
    expect(parseGoogleReturn('psikord://google?sonuc=tamam')).toEqual({ sonuc: 'hata' });
  });
});

describe('runGoogleFlow', () => {
  const client = (post: jest.Mock) => ({ post }) as any;

  it('akışı başlatır, tarayıcıyı açar, kod ve istemci gizlisini döner', async () => {
    const post = jest.fn(async () => ({ url: 'https://google.example/auth', istemci_gizli: 'gizli-1' }));
    const open = jest.fn(async () => ({ type: 'success', url: 'psikord://google?sonuc=tamam&kod=kod-1' }));
    const result = await runGoogleFlow(client(post), 'giris', undefined, { openAuthSession: open as any, returnUrl: 'psikord://google' });
    expect(post).toHaveBeenCalledWith('/api/m/google/baslat', { amac: 'giris', geri_donus: 'psikord://google' });
    expect(open).toHaveBeenCalledWith('https://google.example/auth', 'psikord://google');
    expect(result).toEqual({ sonuc: 'tamam', kod: 'kod-1', istemciGizli: 'gizli-1' });
  });

  it('kayıtta ad soyad ve rolü gönderir', async () => {
    const post = jest.fn(async () => ({ url: 'https://g.example', istemci_gizli: 'g' }));
    const open = jest.fn(async () => ({ type: 'success', url: 'psikord://google?sonuc=kayit_alindi' }));
    const result = await runGoogleFlow(client(post), 'kayit', { ad_soyad: 'Ayşe Yılmaz', rol_talebi: 'doktor' }, { openAuthSession: open as any, returnUrl: 'psikord://google' });
    expect(post).toHaveBeenCalledWith('/api/m/google/baslat', { amac: 'kayit', geri_donus: 'psikord://google', ad_soyad: 'Ayşe Yılmaz', rol_talebi: 'doktor' });
    expect(result.sonuc).toBe('kayit_alindi');
  });

  it.each([{ type: 'cancel' }, { type: 'dismiss' }, { type: 'locked' }])('tarayıcı %j ile kapanırsa iptal döner', async (answer) => {
    const post = jest.fn(async () => ({ url: 'https://g.example', istemci_gizli: 'g' }));
    const result = await runGoogleFlow(client(post), 'giris', undefined, { openAuthSession: jest.fn(async () => answer) as any, returnUrl: 'psikord://google' });
    expect(result.sonuc).toBe('iptal');
  });

  it('başlatma hatasını yukarı fırlatır', async () => {
    const post = jest.fn(async () => {
      throw new ApiError('sunucu', 503, 'kapalı', 'google_kapali');
    });
    await expect(runGoogleFlow(client(post), 'giris', undefined, { openAuthSession: jest.fn() as any, returnUrl: 'psikord://google' })).rejects.toBeInstanceOf(ApiError);
  });
});

describe('kod bozdurma', () => {
  it('giriş kodunu istemci gizlisiyle değiştirir ve oturum yanıtını döner', async () => {
    const { redeemGoogleLogin } = require('../google');
    const post = jest.fn(async () => ({ token: 'tkn', kullanici: { id: 1 } }));
    expect(await redeemGoogleLogin({ post } as any, 'kod-1', 'gizli-1')).toEqual({ token: 'tkn', kullanici: { id: 1 } });
    expect(post).toHaveBeenCalledWith('/api/m/google/degistir', { kod: 'kod-1', istemci_gizli: 'gizli-1' });
  });

  it('bağlama kodunu aynı uç noktada bozdurur ve güncel kullanıcıyı döner', async () => {
    const { redeemGoogleLink } = require('../google');
    const post = jest.fn(async () => ({ baglandi: true, kullanici: { id: 2, google_bagli: true } }));
    expect(await redeemGoogleLink({ post } as any, 'kod-2', 'gizli-2')).toEqual({ id: 2, google_bagli: true });
    expect(post).toHaveBeenCalledWith('/api/m/google/degistir', { kod: 'kod-2', istemci_gizli: 'gizli-2' });
  });

  it('bağlama yanıtı baglandi içermezse hata fırlatır', async () => {
    const { redeemGoogleLink } = require('../google');
    await expect(redeemGoogleLink({ post: jest.fn(async () => ({ kullanici: { id: 2 } })) } as any, 'k', 'g')).rejects.toThrow();
  });
});
