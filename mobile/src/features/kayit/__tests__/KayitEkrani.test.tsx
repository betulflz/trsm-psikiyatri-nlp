import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { KayitEkrani } from '../KayitEkrani';

const mockRegister = jest.fn();
const mockReplace = jest.fn();
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ registerWithGoogle: mockRegister }) }));
jest.mock('expo-router', () => ({ useRouter: () => ({ replace: mockReplace, back: jest.fn() }) }));
jest.mock('react-native-safe-area-context', () => ({ SafeAreaView: ({ children }: any) => children }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('@/ui', () => {
  const { Text, Pressable, TextInput, View } = require('react-native');
  return {
    Text,
    Card: View,
    Button: ({ title, onPress, disabled }: any) => <Pressable accessibilityState={{ disabled: !!disabled }} onPress={disabled ? undefined : onPress}><Text>{title}</Text></Pressable>,
    FormField: ({ label, value, onChangeText }: any) => <TextInput accessibilityLabel={label} value={value} onChangeText={onChangeText} />,
    SegmentedControl: ({ options, onChange }: any) => <View>{options.map((o: any) => <Pressable key={o.value} onPress={() => onChange(o.value)}><Text>{o.label}</Text></Pressable>)}</View>,
    Logo: () => null,
    PressableScale: Pressable,
  };
});

beforeEach(() => jest.clearAllMocks());

function fill(screen: ReturnType<typeof render>, ad = 'Ayşe Yılmaz', rol: string | null = 'Doktor') {
  fireEvent.changeText(screen.getByLabelText('Ad soyad'), ad);
  if (rol) fireEvent.press(screen.getByText(rol));
}

it.each([['ad boş', '', 'Doktor'], ['ad tek harf', 'A', 'Doktor'], ['rol seçilmemiş', 'Ayşe Yılmaz', null]])(
  '%s iken Google düğmesi çalışmaz',
  (_, ad, rol) => {
    const screen = render(<KayitEkrani />);
    fill(screen, ad as string, rol as string | null);
    fireEvent.press(screen.getByText('Google ile devam et'));
    expect(mockRegister).not.toHaveBeenCalled();
  },
);

it('geçerli girişte ad soyadı kırparak ve seçilen rolle Google kaydını başlatır', async () => {
  mockRegister.mockResolvedValue('kayit_alindi');
  const screen = render(<KayitEkrani />);
  fill(screen, '  Ayşe Yılmaz  ', 'Hemşire');
  fireEvent.press(screen.getByText('Google ile devam et'));
  await waitFor(() => expect(mockRegister).toHaveBeenCalledWith('Ayşe Yılmaz', 'hemsire'));
});

it('başvuru alınınca onay bekleme kartı ve giriş ekranına dönüş düğmesi çıkar', async () => {
  mockRegister.mockResolvedValue('kayit_alindi');
  const screen = render(<KayitEkrani />);
  fill(screen);
  fireEvent.press(screen.getByText('Google ile devam et'));
  await waitFor(() => expect(screen.getByText('Başvurunuz alındı')).toBeTruthy());
  fireEvent.press(screen.getByText('Giriş ekranına dön'));
  expect(mockReplace).toHaveBeenCalledWith('/giris');
});

it.each([['iptal', 'İptal edildi'], ['alan_izinsiz', 'Yalnızca Gmail hesapları'], ['bekliyor', 'Onay bekleniyor']])(
  '%s sonucunda mesaj gösterir ve form kalır',
  async (sonuc, baslik) => {
    mockRegister.mockResolvedValue(sonuc);
    const screen = render(<KayitEkrani />);
    fill(screen);
    fireEvent.press(screen.getByText('Google ile devam et'));
    await waitFor(() => expect(screen.getByText(baslik)).toBeTruthy());
    expect(screen.getByLabelText('Ad soyad')).toBeTruthy();
  },
);

it('sunucu hatasında anlaşılır mesaj gösterir', async () => {
  const { ApiError } = require('@/api/errors');
  mockRegister.mockRejectedValue(new ApiError('sunucu', 503, 'Google ile giriş bu sunucuda kapalı.', 'google_kapali'));
  const screen = render(<KayitEkrani />);
  fill(screen);
  fireEvent.press(screen.getByText('Google ile devam et'));
  await waitFor(() => expect(screen.getByText(/kapalı/)).toBeTruthy());
});
