import { Alert } from 'react-native';
import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { KullanicilarEkrani } from '../KullanicilarEkrani';

const mockOnayla = jest.fn(async () => {});
const mockReddet = jest.fn(async () => {});
let mockData: any;
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ client: { put: jest.fn(), post: jest.fn() } }) }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('@/api/hooks', () => ({
  useKullanicilar: () => ({ data: mockData, isError: false, isRefetching: false, refetch: jest.fn() }),
  useKullaniciKarari: () => ({ onayla: mockOnayla, reddet: mockReddet }),
}));
jest.mock('@/ui', () => {
  const { Text, Pressable, TextInput, View } = require('react-native');
  return {
    Text, Card: View, Chip: ({ label }: any) => <Text>{label}</Text>, ErrorState: () => null, Skeleton: () => null,
    Screen: ({ children }: any) => <View>{children}</View>,
    Button: ({ title, onPress }: any) => <Pressable onPress={onPress}><Text>{title}</Text></Pressable>,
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
