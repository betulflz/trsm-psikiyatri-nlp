import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { ApiError } from '@/api/errors';
import { BekleyenRaporEkrani } from '../BekleyenRaporEkrani';
const mockPost = jest.fn();
jest.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ client: { get: jest.fn(async () => ({ id: 5, hasta_id: 2, hasta_adi: 'De*** Ör***', form_kodu: 'DIGER', form_adi: 'Diğer', rapor_tarihi: '2026-11-24', sayfalar: ['Metin'], onerilen_form_kodu: null, durum: 'bekliyor' })), post: mockPost, put: jest.fn(), upload: jest.fn() } }) }));
jest.mock('expo-router', () => ({ useLocalSearchParams: () => ({ id: '5' }), router: { back: jest.fn() } }));
jest.mock('@/ui', () => { const { Text, Pressable, TextInput } = require('react-native'); return { Text, FormField: ({ label, ...props }: any) => <TextInput accessibilityLabel={label} {...props} />, Button: ({ title, onPress, disabled }: any) => <Pressable accessibilityState={{ disabled: !!disabled }} disabled={disabled} onPress={onPress}><Text>{title}</Text></Pressable> }; });

it('kimlik onayı olmadan kaydetmez, onayla ve kaydet gövdesini yollar', async () => {
  mockPost.mockReset().mockResolvedValue({ belge_id: 10 }); const screen = render(<BekleyenRaporEkrani id={5} />);
  await waitFor(() => expect(screen.getByText('Onayla ve kaydet')).toBeTruthy());
  fireEvent.press(screen.getByText('Onayla ve kaydet')); expect(mockPost).not.toHaveBeenCalled();
  fireEvent.press(screen.getByText('Kimlik bilgisi kalmadığını onayla'));
  fireEvent.press(screen.getByText('Onayla ve kaydet'));
  await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/api/m/gelen-kutusu/5/onayla', expect.objectContaining({ kimlik_onayi: true, sayfalar: ['Metin'] })));
});

it('409 karar çakışmasını kullanıcıya gösterir', async () => {
  const { Alert } = require('react-native'); const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  mockPost.mockReset().mockRejectedValue(new ApiError('istek', 409, '', 'zaten_karar_verildi'));
  const screen = render(<BekleyenRaporEkrani id={5} />); await waitFor(() => expect(screen.getByText('Onayla ve kaydet')).toBeTruthy());
  fireEvent.press(screen.getByText('Kimlik bilgisi kalmadığını onayla')); fireEvent.press(screen.getByText('Onayla ve kaydet'));
  await waitFor(() => expect(alert).toHaveBeenCalledWith('Rapor karara bağlandı', 'Bu rapor için zaten karar verilmiş.'));
});
