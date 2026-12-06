import { Alert } from 'react-native';
import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { DoktorDegistir } from '../DoktorDegistir';

const mockPut = jest.fn();
let mockQuery: any;
jest.mock('expo-router', () => ({ router: { back: jest.fn() } }));
jest.mock('lucide-react-native', () => ({ Check: () => null }));
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ client: { put: mockPut }, user: { id: 1 } }) }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));
jest.mock('@/api/hooks', () => ({ useDoktorlar: () => mockQuery }));
jest.mock('@/ui', () => {
  const { Text, Pressable, View } = require('react-native');
  return {
    Text, Card: View, Skeleton: () => <Text>yukleniyor</Text>,
    ErrorState: () => <Text>hata-durumu</Text>,
    PressableScale: ({ children, onPress, accessibilityLabel }: any) => <Pressable accessibilityLabel={accessibilityLabel} onPress={onPress}>{children}</Pressable>,
    Button: ({ title, onPress, disabled }: any) => <Pressable disabled={disabled} onPress={onPress}><Text>{title}</Text></Pressable>,
  };
});

beforeEach(() => {
  jest.clearAllMocks();
  mockQuery = { isError: false, isPending: false, data: [{ id: 1, ad_soyad: 'Ben Doktor' }, { id: 2, ad_soyad: 'Diğer Doktor' }], refetch: jest.fn() };
});

it('yüklenirken iskelet, hatada hata durumu gösterir', () => {
  mockQuery = { ...mockQuery, isPending: true, data: undefined };
  expect(render(<DoktorDegistir hastaId={5} />).getByText('yukleniyor')).toBeTruthy();
  mockQuery = { ...mockQuery, isPending: false, isError: true };
  expect(render(<DoktorDegistir hastaId={5} />).getByText('hata-durumu')).toBeTruthy();
});

it('başka doktor yoksa boş durum mesajı gösterir; kendisi listede çıkmaz', () => {
  mockQuery = { ...mockQuery, data: [{ id: 1, ad_soyad: 'Ben Doktor' }] };
  const screen = render(<DoktorDegistir hastaId={5} />);
  expect(screen.getByText(/başka aktif doktor yok/)).toBeTruthy();
  expect(screen.queryByText('Ben Doktor')).toBeNull();
});

it('doktor seçilmeden devret etkisiz; seçilip onaylanınca PUT gider', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockPut.mockResolvedValue({});
  const screen = render(<DoktorDegistir hastaId={5} />);
  fireEvent.press(screen.getByText('Doktora devret'));
  expect(alert).not.toHaveBeenCalled();
  fireEvent.press(screen.getByLabelText('Diğer Doktor'));
  fireEvent.press(screen.getByText('Doktora devret'));
  const buttons = alert.mock.calls[0][2] as { text: string; onPress?: () => void }[];
  buttons.find((b) => b.text === 'Devret')!.onPress!();
  await waitFor(() => expect(mockPut).toHaveBeenCalledWith('/api/m/hastalar/5/doktor', { doktor_id: 2 }));
  alert.mockRestore();
});
