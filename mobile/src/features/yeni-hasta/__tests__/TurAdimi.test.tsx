import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { TurAdimi } from '../TurAdimi';

jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: {} }) }));
jest.mock('../DateField', () => ({ DateField: () => null }));
jest.mock('@/ui', () => {
  const { Text, Pressable } = require('react-native');
  return { Text, Button: ({ title, onPress, disabled, loading }: any) => <Pressable accessibilityState={{ disabled: !!(disabled || loading) }} disabled={disabled || loading} onPress={onPress}><Text>{title}</Text></Pressable> };
});

import type { ApiClient } from '@/api/client';

const oneri = { form_kodu: 'RH.FR.001', form_adi: 'Bakım Planı – Değerlendirme', kaynak: 'ocr_kod' as const };

function setup() {
  const client = { get: jest.fn(), upload: jest.fn(), post: jest.fn(async () => ({ belge_id: 9, form_kodu: 'RH.FR.004', form_adi: 'Risk Değerlendirme ve Yönetim Planı', tablolar: {}, ilaclar: [], semptom_sayisi: 0, kayit_oncesi_temizlenen: {}, tekrar: false })) };
  const onSaved = jest.fn();
  const screen = render(<TurAdimi client={client as unknown as ApiClient} hastaId={3} hastaAd="Deniz Örnekoğlu" oneri={oneri} sayfalar={['MEVCUT DURUM uykusuz']} onEditText={jest.fn()} onSaved={onSaved} onBack={jest.fn()} />);
  return { client, onSaved, screen };
}

it('önerilen tür başlıkta ve nasıl bulunduğu görünür', () => {
  const { screen } = setup();
  expect(screen.getByText('RH.FR.001 — Bakım Planı – Değerlendirme')).toBeTruthy();
  expect(screen.getByText('başlıktan bulundu')).toBeTruthy();
});

it('tür değiştirilebilir, onay olmadan kaydedilmez, kayıtta seçilen ve önerilen tür gider', async () => {
  const { client, onSaved, screen } = setup();
  fireEvent.press(screen.getByText('Türü değiştir'));
  fireEvent.press(screen.getByText('RH.FR.004 — Risk Değerlendirme ve Yönetim Planı'));
  expect(screen.getByText('RH.FR.004 — Risk Değerlendirme ve Yönetim Planı')).toBeTruthy();
  fireEvent.press(screen.getByText('Raporu kaydet'));
  expect(client.post).not.toHaveBeenCalled();
  fireEvent.press(screen.getByRole('checkbox'));
  fireEvent.press(screen.getByText('Raporu kaydet'));
  await waitFor(() => expect(onSaved).toHaveBeenCalled());
  expect(client.post).toHaveBeenCalledWith('/api/m/raporlar', expect.objectContaining({
    hasta_id: 3, form_kodu: 'RH.FR.004', onerilen_form_kodu: 'RH.FR.001', kimlik_onayi: true,
  }));
});
