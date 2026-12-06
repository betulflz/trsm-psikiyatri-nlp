import { render } from '@testing-library/react-native';
import { PillTabBar } from '../PillTabBar';

let mockUsers: any;
let mockInbox: any;
jest.mock('lucide-react-native', () => {
  const names = ['CalendarDays', 'Folder', 'Inbox', 'LayoutGrid', 'Plus', 'Send', 'Server', 'Settings', 'Users'];
  return Object.fromEntries(names.map((n) => [n, () => null]));
});
jest.mock('react-native-safe-area-context', () => ({ useSafeAreaInsets: () => ({ bottom: 0, top: 0, left: 0, right: 0 }) }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('@/api/hooks', () => ({ useGelenKutusu: () => mockInbox, useKullanicilar: () => mockUsers }));

function bar(visible: any[], index = 0) {
  const routes = visible.map((name) => ({ key: `${name}-k`, name }));
  const props: any = { state: { routes, index }, emitter: { emit: () => ({ defaultPrevented: false }) }, navigateToTab: jest.fn(), visible };
  return render(<PillTabBar {...props} />);
}

beforeEach(() => {
  mockUsers = { data: { bekleyen_sayisi: 0 } };
  mockInbox = { data: [] };
});

it('onay bekleyen hesap varsa Kullanıcılar sekmesinde sayı rozeti çıkar', () => {
  mockUsers = { data: { bekleyen_sayisi: 3 } };
  const screen = bar(['ozet', 'kullanicilar']);
  expect(screen.getByText('3')).toBeTruthy();
});

it('bekleyen hesap yoksa rozet çıkmaz', () => {
  const screen = bar(['ozet', 'kullanicilar']);
  expect(screen.queryByText('0')).toBeNull();
});

it('gelen kutusunda rapor varsa Gelen sekmesinde sayı rozeti çıkar', () => {
  mockInbox = { data: [{}, {}] };
  const screen = bar(['gelen', 'ayarlar']);
  expect(screen.getByText('2')).toBeTruthy();
});

it('rozet yalnızca ilgili sekme görünürse çıkar', () => {
  mockUsers = { data: { bekleyen_sayisi: 5 } };
  const screen = bar(['ozet', 'ayarlar']);
  expect(screen.queryByText('5')).toBeNull();
});
