import { Alert } from 'react-native';
import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { KullanicilarEkrani } from '../KullanicilarEkrani';

const mockOnayla = jest.fn(async () => {});
const mockReddet = jest.fn(async () => {});
const mockRol = jest.fn(async () => {});
const mockDurum = jest.fn(async () => {});
const mockSifre = jest.fn(async () => {});
const mockOturum = jest.fn(async () => {});
let mockData: any;
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ client: { put: jest.fn(), post: jest.fn() }, user: { id: 99 } }) }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('@/api/hooks', () => ({
  useKullanicilar: () => ({ data: mockData, isError: false, isRefetching: false, refetch: jest.fn() }),
  useKullaniciKarari: () => ({ onayla: mockOnayla, reddet: mockReddet }),
  useKullaniciYonetimi: () => ({ rolDegistir: mockRol, durumDegistir: mockDurum, sifreSifirla: mockSifre, oturumuKapat: mockOturum }),
}));
jest.mock('@/ui', () => {
  const { Text, Pressable, TextInput, View } = require('react-native');
  return {
    Text, Card: View, Chip: ({ label }: any) => <Text>{label}</Text>, ErrorState: () => null, Skeleton: () => null,
    Screen: ({ children }: any) => <View>{children}</View>,
    Button: ({ title, onPress, disabled }: any) => <Pressable disabled={disabled} onPress={onPress}><Text>{title}</Text></Pressable>,
    FormField: ({ label, value }: any) => <TextInput accessibilityLabel={label} value={value} />,
    SegmentedControl: ({ options, onChange }: any) => <View>{options.map((o: any) => <Pressable key={o.value} onPress={() => onChange(o.value)}><Text>{o.label}</Text></Pressable>)}</View>,
  };
});

const AKTIF = { id: 1, kullanici_adi: 'doktor', ad_soyad: 'Demo Doktor', rol: 'doktor', google_bagli: false, durum: 'aktif' };
const BEKLEYEN = { id: 7, kullanici_adi: 'yeni', ad_soyad: 'Yeni Kişi', rol: 'doktor', rol_talebi: 'doktor', google_bagli: true, google_eposta: 'yeni@gmail.com', durum: 'bekliyor' };
const REDDEDILEN = { id: 8, kullanici_adi: 'red', ad_soyad: 'Reddedilen Kişi', rol: 'doktor', rol_talebi: 'doktor', google_bagli: true, google_eposta: 'red@gmail.com', durum: 'reddedildi' };

beforeEach(() => {
  jest.clearAllMocks();
  mockData = { kullanicilar: [AKTIF, BEKLEYEN, REDDEDILEN], bekleyen_sayisi: 1 };
});

it('bekleyen hesabı ad, e-posta ve istenen rolle gösterir', () => {
  const screen = render(<KullanicilarEkrani />);
  expect(screen.getByText('Onay bekleyenler (1)')).toBeTruthy();
  expect(screen.getByText('Yeni Kişi')).toBeTruthy();
  expect(screen.getByText('yeni@gmail.com')).toBeTruthy();
  expect(screen.getByText('İstenen rol: Doktor')).toBeTruthy();
});

it('Onayla varsayılan olarak istenen rolle çağırır', async () => {
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Onayla'));
  await waitFor(() => expect(mockOnayla).toHaveBeenCalledWith(7, 'doktor'));
});

it('yönetici rolü değiştirerek onaylayabilir', async () => {
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Hemşire'));
  fireEvent.press(screen.getByText('Onayla'));
  await waitFor(() => expect(mockOnayla).toHaveBeenCalledWith(7, 'hemsire'));
});

it('Reddet önce onay sorar; iptal edilirse hesap reddedilmez', () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Reddet'));
  expect(alert).toHaveBeenCalledTimes(1);
  expect(mockReddet).not.toHaveBeenCalled();
  const buttons = alert.mock.calls[0][2] as { text: string; style?: string }[];
  expect(buttons.map((b) => b.text)).toEqual(['Vazgeç', 'Reddet']);
  expect(buttons[0].style).toBe('cancel');
  alert.mockRestore();
});

it('onay verilince hesabı reddeder', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Reddet'));
  const buttons = alert.mock.calls[0][2] as { text: string; onPress?: () => void }[];
  buttons.find((b) => b.text === 'Reddet')!.onPress!();
  await waitFor(() => expect(mockReddet).toHaveBeenCalledWith(7));
  expect(mockOnayla).not.toHaveBeenCalled();
  alert.mockRestore();
});

it('bekleyen yoksa onay bölümü görünmez', () => {
  mockData = { kullanicilar: [AKTIF], bekleyen_sayisi: 0 };
  const screen = render(<KullanicilarEkrani />);
  expect(screen.queryByText(/Onay bekleyenler/)).toBeNull();
  expect(screen.getByText('Demo Doktor')).toBeTruthy();
});

it('bekleyen kullanıcı ana listede tekrarlanmaz, reddedilen durum etiketiyle görünür', () => {
  const screen = render(<KullanicilarEkrani />);
  expect(screen.getAllByText('Yeni Kişi')).toHaveLength(1);
  expect(screen.getByText('Reddedilen Kişi')).toBeTruthy();
  expect(screen.getByText('Reddedildi')).toBeTruthy();
});


function onayVer(alert: jest.SpyInstance, dugme: string) {
  const buttons = alert.mock.calls[alert.mock.calls.length - 1][2] as { text: string; onPress?: () => void }[];
  buttons.find((b) => b.text === dugme)!.onPress!();
}

it('reddedilen başvuru beklemeye geri alınabilir', async () => {
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Beklemeye geri al'));
  await waitFor(() => expect(mockDurum).toHaveBeenCalledWith(8, 'bekliyor'));
});

it('kapalı hesap yeniden açılabilir ve Kapalı etiketi görünür', async () => {
  mockData = { kullanicilar: [{ ...AKTIF, durum: 'kapali' }], bekleyen_sayisi: 0 };
  const screen = render(<KullanicilarEkrani />);
  expect(screen.getByText('Kapalı')).toBeTruthy();
  expect(screen.queryByText('Hesabı kapat')).toBeNull();
  fireEvent.press(screen.getByText('Hesabı yeniden aç'));
  await waitFor(() => expect(mockDurum).toHaveBeenCalledWith(1, 'aktif'));
});

it('hesabı kapatmak önce onay sorar', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockData = { kullanicilar: [AKTIF], bekleyen_sayisi: 0 };
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Hesabı kapat'));
  expect(mockDurum).not.toHaveBeenCalled();
  onayVer(alert, 'Hesabı kapat');
  await waitFor(() => expect(mockDurum).toHaveBeenCalledWith(1, 'kapali'));
  alert.mockRestore();
});

it('oturumu kapatmak önce onay sorar', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockData = { kullanicilar: [AKTIF], bekleyen_sayisi: 0 };
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Oturumu kapat'));
  expect(mockOturum).not.toHaveBeenCalled();
  onayVer(alert, 'Kapat');
  await waitFor(() => expect(mockOturum).toHaveBeenCalledWith(1));
  alert.mockRestore();
});

it('rol değiştirme: seçim yapılıp onaylanınca çağrılır; aynı rolde kaydet etkisiz', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockData = { kullanicilar: [AKTIF], bekleyen_sayisi: 0 };
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Rolü değiştir'));
  fireEvent.press(screen.getByText('Rolü kaydet'));
  expect(alert).not.toHaveBeenCalled();
  fireEvent.press(screen.getAllByText('Hemşire')[0]);
  fireEvent.press(screen.getByText('Rolü kaydet'));
  onayVer(alert, 'Değiştir');
  await waitFor(() => expect(mockRol).toHaveBeenCalledWith(1, 'hemsire'));
  alert.mockRestore();
});

it('şifre sıfırlama: 8 karakterden kısa şifre gönderilmez, uygun şifre onaydan sonra gider', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockData = { kullanicilar: [AKTIF], bekleyen_sayisi: 0 };
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Şifre sıfırla'));
  fireEvent.changeText(screen.getByLabelText('Geçici şifre (en az 8 karakter)'), 'kisa');
  fireEvent.press(screen.getByText('Şifreyi belirle'));
  expect(alert).not.toHaveBeenCalled();
  fireEvent.changeText(screen.getByLabelText('Geçici şifre (en az 8 karakter)'), 'gecici-sifre-1');
  fireEvent.press(screen.getByText('Şifreyi belirle'));
  onayVer(alert, 'Belirle');
  await waitFor(() => expect(mockSifre).toHaveBeenCalledWith(1, 'gecici-sifre-1'));
  alert.mockRestore();
});

it('kendi hesabında rol/kapatma/şifre eylemleri görünmez', () => {
  mockData = { kullanicilar: [{ ...AKTIF, id: 99 }], bekleyen_sayisi: 0 };
  const screen = render(<KullanicilarEkrani />);
  expect(screen.getByText(/Bu sizin hesabınız/)).toBeTruthy();
  for (const t of ['Rolü değiştir', 'Şifre sıfırla', 'Hesabı kapat', 'Oturumu kapat']) expect(screen.queryByText(t)).toBeNull();
});

it('sunucu hatası satırda gösterilir', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  const { ApiError } = require('@/api/errors');
  mockDurum.mockRejectedValueOnce(new ApiError('istek', 409, 'Bu hesap için bu geçiş yapılamaz.', 'durum_uygun_degil'));
  mockData = { kullanicilar: [AKTIF], bekleyen_sayisi: 0 };
  const screen = render(<KullanicilarEkrani />);
  fireEvent.press(screen.getByText('Hesabı kapat'));
  onayVer(alert, 'Hesabı kapat');
  await waitFor(() => expect(screen.getByText('Bu hesap için bu geçiş yapılamaz.')).toBeTruthy());
  alert.mockRestore();
});
