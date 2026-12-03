import { Alert } from 'react-native';
import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { RandevuEkrani } from '../RandevuEkrani';
import { ApiError } from '@/api/errors';

const mockUpload = jest.fn();
const mockGet = jest.fn();
const mockPut = jest.fn();
const mockClient = { upload: (...a: any[]) => mockUpload(...a), get: (...a: any[]) => mockGet(...a), put: (...a: any[]) => mockPut(...a), post: jest.fn(), getText: jest.fn() };
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ client: mockClient }) }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('expo-document-picker', () => ({ getDocumentAsync: jest.fn(async () => ({ canceled: false, assets: [{ uri: 'file:///fake.csv', name: 'fake.csv', mimeType: 'text/csv' }] })) }));
jest.mock('expo-file-system/legacy', () => ({}));
jest.mock('expo-sharing', () => ({}));
jest.mock('@/ui', () => {
  const { Text, Pressable, View } = require('react-native');
  return {
    Text, Card: View, Screen: ({ children }: any) => <View>{children}</View>, Chip: ({ label }: any) => <Text>{label}</Text>,
    Skeleton: () => <Text>iskelet</Text>,
    EmptyState: ({ title, message }: any) => <><Text>{title}</Text><Text>{message}</Text></>,
    ErrorState: ({ onRetry }: any) => <Pressable onPress={onRetry}><Text>hata-durumu</Text></Pressable>,
    Button: ({ title, onPress }: any) => <Pressable onPress={onPress}><Text>{title}</Text></Pressable>,
  };
});

const HASTA = { id: 11, ad: 'Medine Karatağ', dogum_tarihi: '2000-05-17', bekleyen_rapor: 1 };
const DOKTOR = { id: 3, ad_soyad: 'Demo Doktor' };
beforeEach(() => {
  jest.clearAllMocks();
  mockGet.mockImplementation(async (path: string) => (path.includes('atanmamis') ? { hastalar: [HASTA] } : { doktorlar: [DOKTOR] }));
});

it('yükleme özetini ve elle inceleme uyarısını gösterir', async () => {
  mockUpload.mockResolvedValue({ eklenen: 3, taninmayan_doktor: 1, eslesen_hasta: 2, elle_inceleme_gerekli: 1, bulunan_sutunlar: {} });
  const screen = render(<RandevuEkrani />);
  fireEvent.press(screen.getByText('Dosya seç ve yükle'));
  await waitFor(() => expect(screen.getByText('3 randevu eklendi')).toBeTruthy());
  expect(screen.getByText('1 satırda doktor tanınmadı')).toBeTruthy();
  expect(screen.getByText('1 ad için elle inceleme gerekli')).toBeTruthy();
});

it('başlık eşleşmezse tanınan başlıkları ve eksikleri gösterir', async () => {
  mockUpload.mockRejectedValue(new ApiError('istek', 400, '', 'baslik_bulunamadi', undefined, { adaylar: ['Tarih', 'Ad'], eksik: ['doktor'] }));
  const screen = render(<RandevuEkrani />);
  fireEvent.press(screen.getByText('Dosya seç ve yükle'));
  await waitFor(() => expect(screen.getByText('Tanınan başlıklar: Tarih, Ad; Eksik: doktor')).toBeTruthy());
});

it('atanmamış hastalar ekran açılınca kendiliğinden yüklenir ve bekleyen rapor etiketiyle görünür', async () => {
  const screen = render(<RandevuEkrani />);
  expect(screen.getAllByText('iskelet').length).toBeGreaterThan(0);
  await waitFor(() => expect(screen.getByText('Medine Karatağ')).toBeTruthy());
  expect(mockGet).toHaveBeenCalledWith('/api/m/atanmamis');
  expect(mockGet).toHaveBeenCalledWith('/api/m/doktorlar');
  expect(screen.getByText('1 bekleyen rapor')).toBeTruthy();
  expect(screen.getByText('2000-05-17')).toBeTruthy();
});

it('doğum tarihi olmayan hastada bunu belirtir', async () => {
  mockGet.mockImplementation(async (path: string) => (path.includes('atanmamis') ? { hastalar: [{ ...HASTA, dogum_tarihi: null }] } : { doktorlar: [DOKTOR] }));
  const screen = render(<RandevuEkrani />);
  await waitFor(() => expect(screen.getByText('Doğum tarihi yok')).toBeTruthy());
});

it('doktor düğmesi atamayı yapar, başarıyı bildirir ve listeyi yeniler', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockPut.mockResolvedValue({});
  const screen = render(<RandevuEkrani />);
  await waitFor(() => expect(screen.getByText('Demo Doktor ata')).toBeTruthy());
  const callsBefore = mockGet.mock.calls.length;
  fireEvent.press(screen.getByText('Demo Doktor ata'));
  await waitFor(() => expect(mockPut).toHaveBeenCalledWith('/api/m/hastalar/11/doktor', { doktor_id: 3 }));
  await waitFor(() => expect(alert).toHaveBeenCalledWith('Hasta atandı', 'Medine Karatağ → Demo Doktor'));
  await waitFor(() => expect(mockGet.mock.calls.length).toBeGreaterThan(callsBefore));
  alert.mockRestore();
});

it('atama başarısız olursa kullanıcıya bildirilir', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockPut.mockRejectedValue(new Error('ağ'));
  const screen = render(<RandevuEkrani />);
  await waitFor(() => expect(screen.getByText('Demo Doktor ata')).toBeTruthy());
  fireEvent.press(screen.getByText('Demo Doktor ata'));
  await waitFor(() => expect(alert).toHaveBeenCalledWith('Atama başarısız', 'Hasta atanamadı. Tekrar deneyin.'));
  alert.mockRestore();
});

it('atanmamış hasta yoksa açıklayıcı boş durum gösterir', async () => {
  mockGet.mockImplementation(async (path: string) => (path.includes('atanmamis') ? { hastalar: [] } : { doktorlar: [DOKTOR] }));
  const screen = render(<RandevuEkrani />);
  await waitFor(() => expect(screen.getByText('Atanmamış hasta yok')).toBeTruthy());
});

it('liste yüklenemezse hata durumu gösterir ve tekrar deneme yeniden yükler', async () => {
  mockGet.mockReset().mockRejectedValueOnce(new Error('ağ')).mockImplementation(async (path: string) => (path.includes('atanmamis') ? { hastalar: [HASTA] } : { doktorlar: [DOKTOR] }));
  const screen = render(<RandevuEkrani />);
  await waitFor(() => expect(screen.getByText('hata-durumu')).toBeTruthy());
  fireEvent.press(screen.getByText('hata-durumu'));
  await waitFor(() => expect(screen.getByText('Medine Karatağ')).toBeTruthy());
});
