import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { AyarlarEkrani } from '../AyarlarEkrani';

const mockLinkGoogle = jest.fn();
let mockUser: any;
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ user: mockUser, logout: jest.fn(), linkGoogle: mockLinkGoogle }) }));
jest.mock('@/api/ServerUrlProvider', () => ({ useServerUrl: () => ({ url: 'https://sunucu.example', setUrl: jest.fn() }) }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }), preference: 'sistem', setPreference: jest.fn() }) }));
jest.mock('@/ui', () => {
  const { Text, Pressable, TextInput, View } = require('react-native');
  return {
    Text, Card: View, Chip: ({ label }: any) => <Text>{label}</Text>, Screen: ({ children }: any) => <View>{children}</View>,
    Button: ({ title, onPress }: any) => <Pressable onPress={onPress}><Text>{title}</Text></Pressable>,
    FormField: ({ label, value }: any) => <TextInput accessibilityLabel={label} value={value} />,
    SegmentedControl: () => null,
  };
});

const BASE = { id: 1, kullanici_adi: 'doktor', ad_soyad: 'Demo Doktor', rol: 'doktor', durum: 'aktif' };
beforeEach(() => {
  jest.clearAllMocks();
  mockUser = { ...BASE, google_bagli: false, google_eposta: null };
});

it('Google bağlı değilse bağla düğmesi akışı başlatır ve başarıyı bildirir', async () => {
  mockLinkGoogle.mockResolvedValue('baglandi');
  const screen = render(<AyarlarEkrani />);
  fireEvent.press(screen.getByText('Google hesabını bağla'));
  await waitFor(() => expect(mockLinkGoogle).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(screen.getByText('Google hesabı bağlandı')).toBeTruthy());
});

it.each([['baska_hesapta', 'Hesap başka kullanıcıya bağlı'], ['alan_izinsiz', 'Yalnızca Gmail hesapları'], ['iptal', 'İptal edildi']])(
  'bağlama %s ile bitince mesaj gösterir',
  async (sonuc, baslik) => {
    mockLinkGoogle.mockResolvedValue(sonuc);
    const screen = render(<AyarlarEkrani />);
    fireEvent.press(screen.getByText('Google hesabını bağla'));
    await waitFor(() => expect(screen.getByText(baslik)).toBeTruthy());
  },
);

it('Google bağlıysa e-postayı gösterir ve bağla düğmesi çıkmaz', () => {
  mockUser = { ...BASE, google_bagli: true, google_eposta: 'ayse@gmail.com' };
  const screen = render(<AyarlarEkrani />);
  expect(screen.getByText('ayse@gmail.com')).toBeTruthy();
  expect(screen.queryByText('Google hesabını bağla')).toBeNull();
});

it('bağlama hatasında sunucu mesajını gösterir', async () => {
  const { ApiError } = require('@/api/errors');
  mockLinkGoogle.mockRejectedValue(new ApiError('sunucu', 503, 'Google ile giriş bu sunucuda kapalı.', 'google_kapali'));
  const screen = render(<AyarlarEkrani />);
  fireEvent.press(screen.getByText('Google hesabını bağla'));
  await waitFor(() => expect(screen.getByText(/kapalı/)).toBeTruthy());
});
