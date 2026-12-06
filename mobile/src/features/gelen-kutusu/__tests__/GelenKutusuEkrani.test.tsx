import { fireEvent, render } from '@testing-library/react-native';
import { GelenKutusuEkrani } from '../GelenKutusuEkrani';

let mockQuery: any;
jest.mock('@/api/hooks', () => ({ useGelenKutusu: () => mockQuery }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('lucide-react-native', () => ({ ChevronRight: () => null, Inbox: () => null }));
jest.mock('@/ui', () => {
  const { Text, Pressable, View } = require('react-native');
  return {
    Text, Card: View, PressableScale: Pressable, Chip: ({ label }: any) => <Text>{label}</Text>,
    Screen: ({ children, onRefresh }: any) => <View accessibilityLabel={onRefresh ? 'yenilenebilir' : 'sabit'}>{children}</View>,
    Skeleton: () => <Text>iskelet</Text>,
    EmptyState: ({ title, message }: any) => <><Text>{title}</Text><Text>{message}</Text></>,
    ErrorState: ({ onRetry }: any) => <Pressable onPress={onRetry}><Text>hata-durumu</Text></Pressable>,
  };
});

const RAPOR = { id: 7, hasta_id: 3, hasta_adi: 'Medine Karatağ', form_kodu: 'DIGER', form_adi: 'Diğer belge', rapor_tarihi: '2026-12-03',
                sayfa_sayisi: 2, sayfalar: [], onerilen_form_kodu: null, durum: 'bekliyor', gonderen: 'Hemşire Betül', gonderme_zamani: '2026-12-03T12:25:10+00:00' };
const query = (over: object) => ({ data: undefined, isLoading: false, isError: false, isRefetching: false, refetch: jest.fn(), error: null, ...over });

it('yüklenirken iskelet gösterir, boş mesaj göstermez', () => {
  mockQuery = query({ isLoading: true });
  const screen = render(<GelenKutusuEkrani onOpen={jest.fn()} />);
  expect(screen.getAllByText('iskelet').length).toBeGreaterThan(0);
  expect(screen.queryByText('Bekleyen rapor yok')).toBeNull();
});

it('hatada boş liste yerine hata durumu gösterir ve tekrar deneme yenilemeyi çağırır', () => {
  mockQuery = query({ isError: true, error: new Error('x') });
  const screen = render(<GelenKutusuEkrani onOpen={jest.fn()} />);
  expect(screen.queryByText('Bekleyen rapor yok')).toBeNull();
  fireEvent.press(screen.getByText('hata-durumu'));
  expect(mockQuery.refetch).toHaveBeenCalledTimes(1);
});

it('liste boşsa açıklayıcı boş durum gösterir', () => {
  mockQuery = query({ data: [] });
  const screen = render(<GelenKutusuEkrani onOpen={jest.fn()} />);
  expect(screen.getByText('Bekleyen rapor yok')).toBeTruthy();
});

it('her raporu hasta adı, tür, sayfa sayısı, gönderen ve Türkiye saatiyle gösterir', () => {
  mockQuery = query({ data: [RAPOR] });
  const screen = render(<GelenKutusuEkrani onOpen={jest.fn()} />);
  expect(screen.getByText('Medine Karatağ')).toBeTruthy();
  expect(screen.getByText('Diğer belge · 2 sayfa')).toBeTruthy();
  expect(screen.getByText('Hemşire Betül · 3 Ara 15:25')).toBeTruthy();
});

it('tür adı yoksa form kodunu gösterir; gönderen ya da zaman yoksa yalnız olanı yazar', () => {
  mockQuery = query({ data: [{ ...RAPOR, form_adi: null, gonderen: undefined }] });
  const screen = render(<GelenKutusuEkrani onOpen={jest.fn()} />);
  expect(screen.getByText('DIGER · 2 sayfa')).toBeTruthy();
  expect(screen.getByText('3 Ara 15:25')).toBeTruthy();
});

it('rapora dokununca onOpen rapor numarasıyla çağrılır; ekran çekip yenilemeyi destekler', () => {
  const onOpen = jest.fn();
  mockQuery = query({ data: [RAPOR] });
  const screen = render(<GelenKutusuEkrani onOpen={onOpen} />);
  fireEvent.press(screen.getByLabelText('Medine Karatağ raporunu aç'));
  expect(onOpen).toHaveBeenCalledWith(7);
  expect(screen.getByLabelText('yenilenebilir')).toBeTruthy();
});
