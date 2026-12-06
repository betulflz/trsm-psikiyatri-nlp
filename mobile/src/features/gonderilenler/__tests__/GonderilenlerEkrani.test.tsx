import { fireEvent, render } from '@testing-library/react-native';
import { GonderilenlerEkrani } from '../GonderilenlerEkrani';

let mockQuery: any;
jest.mock('@/api/hooks', () => ({ useGonderilenler: () => mockQuery }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('@/ui', () => {
  const { Text, Pressable, View } = require('react-native');
  return {
    Text, Card: View, Chip: ({ label, tone }: any) => <Text>{`${label}|${tone}`}</Text>,
    Screen: ({ children, onRefresh }: any) => <View accessibilityLabel={onRefresh ? 'yenilenebilir' : 'sabit'}>{children}</View>,
    Skeleton: () => <Text>iskelet</Text>,
    EmptyState: ({ title, message }: any) => <><Text>{title}</Text><Text>{message}</Text></>,
    ErrorState: ({ onRetry }: any) => <Pressable onPress={onRetry}><Text>hata-durumu</Text></Pressable>,
  };
});

const query = (over: object) => ({ data: undefined, isLoading: false, isError: false, isRefetching: false, refetch: jest.fn(), error: null, ...over });
const X = (durum: string, id = 1) => ({ id, hasta_adi: 'Medine Karatağ', form_kodu: 'DIGER', durum, gonderme_zamani: '2026-12-03T12:25:10+00:00' });

it('yüklenirken iskelet, hatada hata durumu gösterir (boş mesaj göstermez)', () => {
  mockQuery = query({ isLoading: true });
  expect(render(<GonderilenlerEkrani />).getAllByText('iskelet').length).toBeGreaterThan(0);
  mockQuery = query({ isError: true, error: new Error('x') });
  const screen = render(<GonderilenlerEkrani />);
  expect(screen.queryByText('Son 8 saatte gönderilen rapor yok')).toBeNull();
  fireEvent.press(screen.getByText('hata-durumu'));
  expect(mockQuery.refetch).toHaveBeenCalledTimes(1);
});

it('liste boşsa açıklayıcı boş durum gösterir', () => {
  mockQuery = query({ data: [] });
  expect(render(<GonderilenlerEkrani />).getByText('Son 8 saatte gönderilen rapor yok')).toBeTruthy();
});

it('her durum kendi renkli etiketiyle gösterilir', () => {
  mockQuery = query({ data: [X('bekliyor', 1), X('onaylandi', 2), X('reddedildi', 3)] });
  const screen = render(<GonderilenlerEkrani />);
  expect(screen.getByText('Bekliyor|highlight')).toBeTruthy();
  expect(screen.getByText('Onaylandı|accent')).toBeTruthy();
  expect(screen.getByText('Reddedildi|danger')).toBeTruthy();
});

it('hasta adı, form kodu ve Türkiye saatini gösterir; çekip yenilemeyi destekler', () => {
  mockQuery = query({ data: [X('bekliyor')] });
  const screen = render(<GonderilenlerEkrani />);
  expect(screen.getByText('Medine Karatağ')).toBeTruthy();
  expect(screen.getByText('DIGER · 3 Ara 15:25')).toBeTruthy();
  expect(screen.getByLabelText('yenilenebilir')).toBeTruthy();
});

it('bilinmeyen durumu olduğu gibi gösterir', () => {
  mockQuery = query({ data: [X('inceleniyor')] });
  expect(render(<GonderilenlerEkrani />).getByText('inceleniyor|neutral')).toBeTruthy();
});
