import { fireEvent, render, waitFor } from '@testing-library/react-native';
import Giris from '../../../../app/giris';

const mockLoginWithGoogle = jest.fn();
const mockPush = jest.fn();
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ login: jest.fn(), loginWithGoogle: mockLoginWithGoogle }) }));
jest.mock('@/api/ServerUrlProvider', () => ({ useServerUrl: () => ({ url: 'https://sunucu.example' }) }));
jest.mock('@/features/baglanti/SunucuAdresi', () => ({ SunucuAdresi: () => null }));
jest.mock('expo-router', () => ({ useRouter: () => ({ push: mockPush }) }));
jest.mock('react-native-safe-area-context', () => ({ SafeAreaView: ({ children }: any) => children }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('@/ui', () => {
  const { Text, Pressable, TextInput } = require('react-native');
  return {
    Text,
    Logo: () => null,
    PressableScale: Pressable,
    Button: ({ title, onPress, disabled }: any) => <Pressable onPress={disabled ? undefined : onPress}><Text>{title}</Text></Pressable>,
    FormField: ({ label, value, onChangeText, error }: any) => <><TextInput accessibilityLabel={label} value={value} onChangeText={onChangeText} />{error ? <Text>{error}</Text> : null}</>,
  };
});

beforeEach(() => jest.clearAllMocks());

it('Google ile giriş düğmesi etkindir ve girişi başlatır', async () => {
  mockLoginWithGoogle.mockResolvedValue('tamam');
  const screen = render(<Giris />);
  fireEvent.press(screen.getByText('Google ile giriş'));
  await waitFor(() => expect(mockLoginWithGoogle).toHaveBeenCalledTimes(1));
});

it.each([['bekliyor', 'Onay bekleniyor'], ['reddedildi', 'Başvuru reddedildi'], ['iptal', 'İptal edildi'], ['alan_izinsiz', 'Yalnızca Gmail hesapları']])(
  '%s sonucunda mesajı gösterir',
  async (sonuc, baslik) => {
    mockLoginWithGoogle.mockResolvedValue(sonuc);
    const screen = render(<Giris />);
    fireEvent.press(screen.getByText('Google ile giriş'));
    await waitFor(() => expect(screen.getByText(baslik)).toBeTruthy());
  },
);

it('kayıtlı olmayan Google hesabında kayıt olmayı önerir', async () => {
  mockLoginWithGoogle.mockResolvedValue('kayitli_degil');
  const screen = render(<Giris />);
  fireEvent.press(screen.getByText('Google ile giriş'));
  await waitFor(() => expect(screen.getByText('Kayıt bulunamadı')).toBeTruthy());
  fireEvent.press(screen.getByText('Google ile kayıt ol'));
  expect(mockPush).toHaveBeenCalledWith('/kayit');
});

it('hesabın yok mu bağlantısı kayıt ekranına gider', () => {
  const screen = render(<Giris />);
  fireEvent.press(screen.getByText('Hesabın yok mu? Google ile kayıt ol'));
  expect(mockPush).toHaveBeenCalledWith('/kayit');
});

it('Google hatasında sunucu mesajını gösterir', async () => {
  const { ApiError } = require('@/api/errors');
  mockLoginWithGoogle.mockRejectedValue(new ApiError('sunucu', 503, 'Google ile giriş bu sunucuda kapalı.', 'google_kapali'));
  const screen = render(<Giris />);
  fireEvent.press(screen.getByText('Google ile giriş'));
  await waitFor(() => expect(screen.getByText(/kapalı/)).toBeTruthy());
});
