import { render } from '@testing-library/react-native';
import { FormField } from '../FormField';

jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: new Proxy({}, { get: () => '#000' }) }) }));

it('görünür etiketi ekran okuyucu etiketi olarak da verir', () => {
  const screen = render(<FormField label="Ad soyad" value="" onChangeText={() => {}} />);
  expect(screen.getByLabelText('Ad soyad')).toBeTruthy();
});

it('çağıranın verdiği erişilebilirlik etiketi öncelik taşır', () => {
  const screen = render(<FormField label="Ad" accessibilityLabel="Hastanın adı" value="" onChangeText={() => {}} />);
  expect(screen.getByLabelText('Hastanın adı')).toBeTruthy();
});
