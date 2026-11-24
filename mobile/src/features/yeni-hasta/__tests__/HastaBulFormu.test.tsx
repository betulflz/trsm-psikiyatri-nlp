import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { ApiError } from '@/api/errors';
import { HastaBulFormu } from '../HastaBulFormu';
import type { ApiClient } from '@/api/client';

jest.mock('@/ui', () => { const { Text, Pressable, TextInput } = require('react-native'); return {
  Text, FormField: ({ label, ...props }: any) => <TextInput accessibilityLabel={label} {...props} />,
  Button: ({ title, onPress }: any) => <Pressable onPress={onPress}><Text>{title}</Text></Pressable>,
}; });
function setup(post: jest.Mock) { const client = { post, get: jest.fn(), put: jest.fn(), upload: jest.fn() }; const onSelect = jest.fn(); const screen = render(<HastaBulFormu client={client as unknown as ApiClient} onSelect={onSelect} />); return { screen, onSelect, client }; }

it('tam eşleşmeyi seçime iletir', async () => {
  const { screen, onSelect, client } = setup(jest.fn(async () => ({ bulundu: true, hasta: { id: 9, ad: 'De*** Ör***' } })));
  fireEvent.changeText(screen.getByLabelText('Ad soyad'), 'Deneme Örnekoğlu'); fireEvent.changeText(screen.getByLabelText('Doğum tarihi (YYYY-AA-GG)'), '1980-02-01'); fireEvent.press(screen.getByText('Bul'));
  await waitFor(() => expect(onSelect).toHaveBeenCalledWith({ id: 9, ad: 'De*** Ör***' }));
  expect(client.post).toHaveBeenCalledWith('/api/m/hastalar/bul', { ad_soyad: 'Deneme Örnekoğlu', dogum_tarihi: '1980-02-01' });
});

it('bulunamadı ve hız sınırı mesajlarını gösterir', async () => {
  const { screen, client } = setup(jest.fn().mockResolvedValueOnce({ bulundu: false }).mockRejectedValueOnce(new ApiError('istek', 429, '', 'arama_siniri')));
  fireEvent.changeText(screen.getByLabelText('Ad soyad'), 'X'); fireEvent.changeText(screen.getByLabelText('Doğum tarihi (YYYY-AA-GG)'), '1980-02-01'); fireEvent.press(screen.getByText('Bul'));
  await waitFor(() => expect(screen.getByText(/Bu bilgilerle hasta bulunamadı/)).toBeTruthy());
  fireEvent.press(screen.getByText('Bul')); await waitFor(() => expect(screen.getByText(/Çok fazla arama yaptınız/)).toBeTruthy());
  expect(client.post).toHaveBeenCalledTimes(2);
});
