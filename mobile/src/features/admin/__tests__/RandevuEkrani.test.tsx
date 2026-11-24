import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { RandevuEkrani } from '../RandevuEkrani';
import { ApiError } from '@/api/errors';
const mockUpload = jest.fn();
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ client: { upload: mockUpload, get: jest.fn(async () => ({ hastalar: [], doktorlar: [] })), put: jest.fn(), post: jest.fn() } }) }));
jest.mock('expo-document-picker', () => ({ getDocumentAsync: jest.fn(async () => ({ canceled: false, assets: [{ uri: 'file:///fake.csv', name: 'fake.csv', mimeType: 'text/csv' }] })) }));
jest.mock('@/ui', () => { const { Text, Pressable } = require('react-native'); return { Text, Button: ({ title, onPress }: any) => <Pressable onPress={onPress}><Text>{title}</Text></Pressable> }; });

it('yükleme özetini ve elle inceleme uyarısını gösterir', async () => {
  mockUpload.mockResolvedValue({ eklenen: 3, taninmayan_doktor: 1, eslesen_hasta: 2, elle_inceleme_gerekli: 1, bulunan_sutunlar: {} });
  const screen = render(<RandevuEkrani />); fireEvent.press(screen.getByText('Dosya seç ve yükle'));
  await waitFor(() => expect(screen.getByText('3 randevu eklendi')).toBeTruthy());
  expect(screen.getByText('1 satırda doktor tanınmadı')).toBeTruthy();
  expect(screen.getByText('1 ad için elle inceleme gerekli')).toBeTruthy();
});

it('başlık eşleşmezse tanınan başlıkları ve eksikleri gösterir', async () => {
  mockUpload.mockRejectedValue(new ApiError('istek', 400, '', 'baslik_bulunamadi', undefined, { adaylar: ['Tarih', 'Ad'], eksik: ['doktor'] }));
  const screen = render(<RandevuEkrani />); fireEvent.press(screen.getByText('Dosya seç ve yükle'));
  await waitFor(() => expect(screen.getByText('Tanınan başlıklar: Tarih, Ad; Eksik: doktor')).toBeTruthy());
});
