import { render } from '@testing-library/react-native';
import { Text } from 'react-native';
import { rolesForTab } from '@/lib/roleTabs';
import { RoleGuard } from '../RoleGuard';

let mockUser: any;
jest.mock('../AuthProvider', () => ({ useAuth: () => ({ user: mockUser }) }));
jest.mock('@/ui', () => {
  const { Text, View } = require('react-native');
  return { Screen: ({ children }: any) => <View>{children}</View>, ErrorState: () => <Text>Erişim yok</Text> };
});

it('hemşire "yeni" sekmesinin kapısından geçer', () => {
  mockUser = { id: 1, rol: 'hemsire' };
  const screen = render(<RoleGuard allow={rolesForTab('yeni')}><Text>Yeni rapor ekranı</Text></RoleGuard>);
  expect(screen.getByText('Yeni rapor ekranı')).toBeTruthy();
  expect(screen.queryByText('Erişim yok')).toBeNull();
});

it('admin "yeni" sekmesinin kapısından geçemez', () => {
  mockUser = { id: 2, rol: 'admin' };
  const screen = render(<RoleGuard allow={rolesForTab('yeni')}><Text>Yeni rapor ekranı</Text></RoleGuard>);
  expect(screen.getByText('Erişim yok')).toBeTruthy();
  expect(screen.queryByText('Yeni rapor ekranı')).toBeNull();
});
