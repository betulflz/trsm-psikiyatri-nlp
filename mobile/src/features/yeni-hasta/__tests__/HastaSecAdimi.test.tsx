import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';
import type { ApiClient } from '@/api/client';
import { ApiError } from '@/api/errors';
import { HastaSecAdimi } from '../HastaSecAdimi';

jest.mock('@/api/hooks', () => ({ useHastalar: () => ({ data: [], isLoading: false, refetch: jest.fn() }) }));
jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: {} }) }));
jest.mock('../KimlikAdimi', () => ({
  KimlikAdimi: ({ onNext, nextTitle, onChange }: any) => {
    const { Pressable, Text, View } = require('react-native');
    return (
      <View>
        <Pressable onPress={() => onChange({ dogumTarihi: '1974-01-01', cinsiyet: 'Kadın' })}><Text>doldur</Text></Pressable>
        <Pressable onPress={onNext}><Text>{nextTitle}</Text></Pressable>
      </View>
    );
  },
}));
jest.mock('../dogrulama', () => ({ validateKimlik: () => ({}) }));
jest.mock('@/ui', () => {
  const { Text, Pressable, TextInput } = require('react-native');
  return {
    Text,
    FormField: ({ value, onChangeText }: any) => <TextInput accessibilityLabel="Hasta ara" value={value} onChangeText={onChangeText} />,
    Button: ({ title, onPress }: any) => <Pressable onPress={onPress}><Text>{title}</Text></Pressable>,
  };
});

it('409 durumunda kayıtlı hastanın sunucudaki bilgisi gösterilir ve o adla seçilir', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  const client = {
    post: jest.fn(async () => { throw new ApiError('istek', 409, 'Aynı bilgilerle kayıtlı bir hasta var.', 'hasta_var', 41); }),
    get: jest.fn(async () => ({ id: 41, ad: 'ARŞİV KLASÖR ADI', cinsiyet: 'Kadın', yas: 52, dosya_no: 'X' })),
    upload: jest.fn(),
  };
  const onSelect = jest.fn();
  const screen = render(<HastaSecAdimi client={client as unknown as ApiClient} onSelect={onSelect} />);
  fireEvent.changeText(screen.getByLabelText('Hasta ara'), 'Deniz Örnek');
  fireEvent.press(screen.getByText('+ Yeni hasta kaydet'));
  fireEvent.press(screen.getByText('doldur'));
  fireEvent.press(screen.getByText('Hastayı kaydet ve devam et'));
  await waitFor(() => expect(alert).toHaveBeenCalled());
  expect(client.get).toHaveBeenCalledWith('/api/m/hastalar/41');
  const [, message, buttons] = alert.mock.calls[0] as any;
  expect(message).toContain('ARŞİV KLASÖR ADI');
  expect(message).toContain('Kadın');
  expect(message).toContain('52 yaş');
  buttons.find((b: any) => b.text === 'Onu seç').onPress();
  expect(onSelect).toHaveBeenCalledWith({ id: 41, ad: 'ARŞİV KLASÖR ADI' });
});
