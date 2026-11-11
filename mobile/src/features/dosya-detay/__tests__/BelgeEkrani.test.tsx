import { render } from '@testing-library/react-native';
import type { BelgeDetayi } from '@/api/types';
import { BelgeIcerigi } from '../BelgeEkrani';

jest.mock('lucide-react-native', () => ({ ChevronLeft: () => null }));
jest.mock('@/api/hooks', () => ({ useBelge: jest.fn() }));
jest.mock('react-native-safe-area-context', () => ({ useSafeAreaInsets: () => ({ top: 0, bottom: 0 }) }));
jest.mock('expo-router', () => ({ router: { back: jest.fn() } }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: {} }) }));
jest.mock('@/ui', () => {
  const { Text, View } = require('react-native');
  return { Text, Chip: ({ label }: any) => <Text>{label}</Text>, Card: View, Skeleton: View, ErrorState: () => null };
});

const belge = (over: Partial<BelgeDetayi> = {}): BelgeDetayi => ({
  id: 7, hasta_id: 3, form_kodu: 'RH.FR.005', form_adi: 'Hasta Takip Formu', tarih: '2026-11-01', kaynak: 'mobil',
  sayfalar: [{ sayfa_no: 1, metin: 'ilk sayfa metni' }, { sayfa_no: 2, metin: 'ikinci sayfa metni' }],
  ...over,
});

it('tür başlığı ve sayfa sayfa metin görünür', () => {
  const screen = render(<BelgeIcerigi belge={belge()} />);
  expect(screen.getByText('RH.FR.005 — Hasta Takip Formu')).toBeTruthy();
  expect(screen.getByText('Sayfa 1')).toBeTruthy();
  expect(screen.getByText('Sayfa 2')).toBeTruthy();
  expect(screen.getByText('ilk sayfa metni')).toBeTruthy();
  expect(screen.getByText('ikinci sayfa metni')).toBeTruthy();
  expect(screen.getByText('mobil')).toBeTruthy();
});

it('türü bilinmeyen arşiv belgesi "Türü belirsiz" başlığıyla görünür', () => {
  const screen = render(<BelgeIcerigi belge={belge({ form_kodu: null, form_adi: 'Türü belirsiz', kaynak: 'excel' })} />);
  expect(screen.getByText('Türü belirsiz')).toBeTruthy();
  expect(screen.getByText('arşiv')).toBeTruthy();
});

it('Diğer belge kodsuz başlıkla görünür', () => {
  const screen = render(<BelgeIcerigi belge={belge({ form_kodu: 'DIGER', form_adi: 'Diğer belge' })} />);
  expect(screen.getByText('Diğer belge')).toBeTruthy();
});
