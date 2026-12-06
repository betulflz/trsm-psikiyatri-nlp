import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { SifreDegistirKarti, sifreSorunu } from '../SifreDegistirKarti';

const mockChange = jest.fn();
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ changePassword: mockChange }) }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('@/ui', () => {
  const { Text, Pressable, TextInput, View } = require('react-native');
  return {
    Text, Card: View,
    Button: ({ title, onPress }: any) => <Pressable onPress={onPress}><Text>{title}</Text></Pressable>,
    FormField: ({ label, value, onChangeText }: any) => <TextInput accessibilityLabel={label} value={value} onChangeText={onChangeText} />,
  };
});

beforeEach(() => jest.clearAllMocks());

describe('sifreSorunu', () => {
  it.each([
    ['', 'yenisifre1', 'yenisifre1', /Mevcut/],
    ['eski-sifre', 'kisa', 'kisa', /en az 8/],
    ['eski-sifre', 'eski-sifre', 'eski-sifre', /farklı/],
    ['eski-sifre', 'yenisifre1', 'yenisifre2', /aynı değil/],
  ])('%j / %j / %j sorun bildirir', (e, y, t, beklenen) => {
    expect(sifreSorunu(e, y, t)).toMatch(beklenen);
  });
  it('geçerli girişte null döner', () => expect(sifreSorunu('eski-sifre', 'yenisifre1', 'yenisifre1')).toBeNull());
});

function ac() {
  const screen = render(<SifreDegistirKarti />);
  fireEvent.press(screen.getByText('Şifreyi değiştir'));
  return screen;
}

it('form kapalı başlar; açılınca üç alan görünür', () => {
  const screen = render(<SifreDegistirKarti />);
  expect(screen.queryByLabelText('Mevcut şifre')).toBeNull();
  fireEvent.press(screen.getByText('Şifreyi değiştir'));
  expect(screen.getByLabelText('Mevcut şifre')).toBeTruthy();
  expect(screen.getByLabelText('Yeni şifre')).toBeTruthy();
  expect(screen.getByLabelText('Yeni şifre (tekrar)')).toBeTruthy();
});

it('uyumsuz tekrarda sunucuya gitmez ve hata gösterir', () => {
  const screen = ac();
  fireEvent.changeText(screen.getByLabelText('Mevcut şifre'), 'eski-sifre');
  fireEvent.changeText(screen.getByLabelText('Yeni şifre'), 'yenisifre1');
  fireEvent.changeText(screen.getByLabelText('Yeni şifre (tekrar)'), 'baska-sifre');
  fireEvent.press(screen.getByText('Şifreyi kaydet'));
  expect(mockChange).not.toHaveBeenCalled();
  expect(screen.getByText('Yeni şifreler aynı değil.')).toBeTruthy();
});

it('geçerli girişte changePassword çağrılır ve başarı mesajı çıkar', async () => {
  mockChange.mockResolvedValue(undefined);
  const screen = ac();
  fireEvent.changeText(screen.getByLabelText('Mevcut şifre'), 'eski-sifre');
  fireEvent.changeText(screen.getByLabelText('Yeni şifre'), 'yenisifre1');
  fireEvent.changeText(screen.getByLabelText('Yeni şifre (tekrar)'), 'yenisifre1');
  fireEvent.press(screen.getByText('Şifreyi kaydet'));
  await waitFor(() => expect(mockChange).toHaveBeenCalledWith('eski-sifre', 'yenisifre1'));
  await waitFor(() => expect(screen.getByText(/Şifreniz değiştirildi/)).toBeTruthy());
  expect(screen.queryByLabelText('Mevcut şifre')).toBeNull();
});

it('sunucu hatasında (yanlış mevcut şifre) mesaj gösterilir ve form açık kalır', async () => {
  const { ApiError } = require('@/api/errors');
  mockChange.mockRejectedValue(new ApiError('istek', 400, 'Mevcut şifre hatalı.', 'eski_sifre_hatali'));
  const screen = ac();
  fireEvent.changeText(screen.getByLabelText('Mevcut şifre'), 'yanlis-sifre');
  fireEvent.changeText(screen.getByLabelText('Yeni şifre'), 'yenisifre1');
  fireEvent.changeText(screen.getByLabelText('Yeni şifre (tekrar)'), 'yenisifre1');
  fireEvent.press(screen.getByText('Şifreyi kaydet'));
  await waitFor(() => expect(screen.getByText('Mevcut şifre hatalı.')).toBeTruthy());
  expect(screen.getByLabelText('Mevcut şifre')).toBeTruthy();
});
