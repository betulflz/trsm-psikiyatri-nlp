import { Alert } from 'react-native';
import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { ApiError } from '@/api/errors';
import { BekleyenRaporEkrani } from '../BekleyenRaporEkrani';

const mockPost = jest.fn();
const mockGet = jest.fn();
const mockBack = jest.fn();
const RAPOR = {
  id: 5, hasta_id: 2, hasta_adi: 'De*** Ör***', form_kodu: 'DIGER', form_adi: 'Diğer', rapor_tarihi: '2026-11-24',
  sayfa_sayisi: 2, sayfalar: ['Birinci metin', 'İkinci metin'], onerilen_form_kodu: null, durum: 'bekliyor',
  gonderen: 'Hemşire Betül', gonderme_zamani: '2026-12-03T12:25:10+00:00',
};
const mockClient = { get: (...a: any[]) => mockGet(...a), post: (...a: any[]) => mockPost(...a), put: jest.fn(), upload: jest.fn() }; // gerçek uygulamadaki gibi sabit nesne
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ client: mockClient }) }));
jest.mock('expo-router', () => ({ useLocalSearchParams: () => ({ id: '5' }), router: { back: (...a: any[]) => mockBack(...a) } }));
jest.mock('react-native-safe-area-context', () => ({ SafeAreaView: ({ children }: any) => children }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }), name: 'light' }) }));
jest.mock('lucide-react-native', () => ({ Check: () => null, ChevronLeft: () => null }));
jest.mock('@/features/yeni-hasta/DateField', () => {
  const { Text } = require('react-native');
  return { DateField: ({ label, value }: any) => <Text>{`${label}: ${value}`}</Text> };
});
jest.mock('@/ui', () => {
  const { Text, Pressable, TextInput, View } = require('react-native');
  return {
    Text, Card: View, Screen: ({ children }: any) => <View>{children}</View>, Chip: ({ label }: any) => <Text>{label}</Text>,
    Skeleton: () => <Text>iskelet</Text>,
    ErrorState: ({ onRetry }: any) => <Pressable onPress={onRetry}><Text>hata-durumu</Text></Pressable>,
    FormField: ({ label, ...props }: any) => <TextInput accessibilityLabel={label} {...props} />,
    Button: ({ title, onPress, disabled }: any) => <Pressable accessibilityState={{ disabled: !!disabled }} disabled={disabled} onPress={onPress}><Text>{title}</Text></Pressable>,
  };
});

beforeEach(() => {
  jest.clearAllMocks();
  mockGet.mockResolvedValue(RAPOR);
});
const ready = async (screen: ReturnType<typeof render>) => waitFor(() => expect(screen.getByText('Onayla ve kaydet')).toBeTruthy());

it('kimlik onayı olmadan kaydetmez, onayla ve kaydet gövdesini yollar', async () => {
  mockPost.mockReset().mockResolvedValue({ belge_id: 10 });
  const screen = render(<BekleyenRaporEkrani id={5} />);
  await ready(screen);
  fireEvent.press(screen.getByText('Onayla ve kaydet'));
  expect(mockPost).not.toHaveBeenCalled();
  fireEvent.press(screen.getByText('Kimlik bilgisi kalmadığını onayla'));
  fireEvent.press(screen.getByText('Onayla ve kaydet'));
  await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/api/m/gelen-kutusu/5/onayla', expect.objectContaining({ kimlik_onayi: true, sayfalar: ['Birinci metin', 'İkinci metin'], form_kodu: 'DIGER', rapor_tarihi: '2026-11-24' })));
});

it('409 karar çakışmasını kullanıcıya gösterir', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockPost.mockReset().mockRejectedValue(new ApiError('istek', 409, '', 'zaten_karar_verildi'));
  const screen = render(<BekleyenRaporEkrani id={5} />);
  await ready(screen);
  fireEvent.press(screen.getByText('Kimlik bilgisi kalmadığını onayla'));
  fireEvent.press(screen.getByText('Onayla ve kaydet'));
  await waitFor(() => expect(alert).toHaveBeenCalledWith('Rapor karara bağlandı', 'Bu rapor için zaten karar verilmiş.'));
  alert.mockRestore();
});

it('yüklenirken iskelet gösterir; yükleme hatasında hata durumu çıkar ve tekrar deneme yeniden yükler', async () => {
  mockGet.mockReset().mockRejectedValueOnce(new Error('ağ')).mockResolvedValue(RAPOR);
  const screen = render(<BekleyenRaporEkrani id={5} />);
  expect(screen.getAllByText('iskelet').length).toBeGreaterThan(0);
  await waitFor(() => expect(screen.getByText('hata-durumu')).toBeTruthy());
  fireEvent.press(screen.getByText('hata-durumu'));
  await ready(screen);
  expect(mockGet).toHaveBeenCalledTimes(2);
});

it('başlıkta hasta, tür, gönderen ve Türkiye saatini; sayfaları ayrı etiketli alanlarda gösterir', async () => {
  const screen = render(<BekleyenRaporEkrani id={5} />);
  await ready(screen);
  expect(screen.getByText('De*** Ör***')).toBeTruthy();
  expect(screen.getByText('Diğer')).toBeTruthy();
  expect(screen.getByText('Gönderen: Hemşire Betül · 3 Ara 15:25')).toBeTruthy();
  expect(screen.getByLabelText('Sayfa 1 / 2').props.value).toBe('Birinci metin');
  expect(screen.getByLabelText('Sayfa 2 / 2').props.value).toBe('İkinci metin');
  expect(screen.getByText('Rapor tarihi: 2026-11-24')).toBeTruthy();
});

it('sayfa metni düzenlenince onay gövdesine düzenlenmiş metin gider', async () => {
  mockPost.mockReset().mockResolvedValue({ belge_id: 10 });
  const screen = render(<BekleyenRaporEkrani id={5} />);
  await ready(screen);
  fireEvent.changeText(screen.getByLabelText('Sayfa 2 / 2'), 'Düzeltilmiş metin');
  fireEvent.press(screen.getByText('Kimlik bilgisi kalmadığını onayla'));
  fireEvent.press(screen.getByText('Onayla ve kaydet'));
  await waitFor(() => expect(mockPost).toHaveBeenCalledWith(expect.any(String), expect.objectContaining({ sayfalar: ['Birinci metin', 'Düzeltilmiş metin'] })));
});

it('kimlik onayı ekran okuyucuya işaret kutusu olarak bildirilir ve işaretlenince değişir', async () => {
  const screen = render(<BekleyenRaporEkrani id={5} />);
  await ready(screen);
  const kutu = () => screen.getByRole('checkbox');
  expect(kutu().props.accessibilityState.checked).toBe(false);
  fireEvent.press(kutu());
  expect(kutu().props.accessibilityState.checked).toBe(true);
  fireEvent.press(kutu());
  expect(kutu().props.accessibilityState.checked).toBe(false);
});

it('geri düğmesi önceki ekrana döner', async () => {
  const screen = render(<BekleyenRaporEkrani id={5} />);
  await ready(screen);
  fireEvent.press(screen.getByLabelText('Geri'));
  expect(mockBack).toHaveBeenCalledTimes(1);
});

it('Reddet önce onay sorar, onaylanınca reddeder ve geri döner', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockPost.mockReset().mockResolvedValue({});
  const screen = render(<BekleyenRaporEkrani id={5} />);
  await ready(screen);
  fireEvent.press(screen.getByText('Reddet'));
  expect(mockPost).not.toHaveBeenCalled();
  const buttons = alert.mock.calls[0][2] as { text: string; onPress?: () => void }[];
  buttons.find((b) => b.text === 'Reddet')!.onPress!();
  await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/api/m/gelen-kutusu/5/reddet', {}));
  await waitFor(() => expect(mockBack).toHaveBeenCalled());
  alert.mockRestore();
});

it('reddetme başarısız olursa kullanıcı bilgilendirilir ve ekrandan çıkılmaz', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockPost.mockReset().mockRejectedValue(new Error('ağ'));
  const screen = render(<BekleyenRaporEkrani id={5} />);
  await ready(screen);
  fireEvent.press(screen.getByText('Reddet'));
  const buttons = alert.mock.calls[0][2] as { text: string; onPress?: () => void }[];
  buttons.find((b) => b.text === 'Reddet')!.onPress!();
  await waitFor(() => expect(alert).toHaveBeenCalledWith('Reddedilemedi', 'Rapor reddedilemedi. Tekrar deneyin.'));
  expect(mockBack).not.toHaveBeenCalled();
  alert.mockRestore();
});
