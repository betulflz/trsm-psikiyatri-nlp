import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';
import { ApiError } from '@/api/errors';
import { TurAdimi } from '../TurAdimi';

jest.mock('@/theme/ThemeProvider', () => ({ useTheme: () => ({ colors: {} }) }));
jest.mock('../DateField', () => ({ DateField: () => null }));
jest.mock('@/ui', () => {
  const { Text, Pressable } = require('react-native');
  return { Text, Button: ({ title, onPress, disabled, loading }: any) => <Pressable accessibilityState={{ disabled: !!(disabled || loading) }} disabled={disabled || loading} onPress={onPress}><Text>{title}</Text></Pressable> };
});

import type { ApiClient } from '@/api/client';

const oneri = { form_kodu: 'RH.FR.001', form_adi: 'Bakım Planı – Değerlendirme', kaynak: 'ocr_kod' as const };

const sonuc = (tekrar: boolean) => ({ belge_id: 9, form_kodu: 'RH.FR.004', form_adi: 'Risk Değerlendirme ve Yönetim Planı', tablolar: {}, ilaclar: [], semptom_sayisi: 0, kayit_oncesi_temizlenen: {}, tekrar });

function setup(post: jest.Mock = jest.fn(async () => sonuc(false))) {
  const client = { get: jest.fn(), upload: jest.fn(), post };
  const onSaved = jest.fn();
  const onPending = jest.fn();
  const onOpenFile = jest.fn();
  const screen = render(<TurAdimi client={client as unknown as ApiClient} hastaId={3} hastaAd="Deniz Örnekoğlu" oneri={oneri} sayfalar={['MEVCUT DURUM uykusuz']} istekKimligi="istek-sabit-0001" onEditText={jest.fn()} onSaved={onSaved} onPending={onPending} onOpenFile={onOpenFile} onBack={jest.fn()} />);
  return { client, onSaved, onPending, onOpenFile, screen };
}

async function kaydet(screen: ReturnType<typeof setup>['screen']) {
  fireEvent.press(screen.getByRole('checkbox'));
  fireEvent.press(screen.getByText('Raporu kaydet'));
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

it('istek kimliği ekrandan gelir (yeniden açılınca değişmez)', async () => {
  const { client, onSaved, screen } = setup();
  await kaydet(screen);
  await waitFor(() => expect(onSaved).toHaveBeenCalled());
  expect(client.post).toHaveBeenCalledWith('/api/m/raporlar', expect.objectContaining({ istek_kimligi: 'istek-sabit-0001' }));
});

it('sunucu raporu tekrar sayarsa doktor son düzenlemelerin gitmediği konusunda uyarılır', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  const { onSaved, screen } = setup(jest.fn(async () => sonuc(true)));
  await kaydet(screen);
  await waitFor(() => expect(onSaved).toHaveBeenCalled());
  expect(alert.mock.calls[0][1]).toContain('daha önce kaydedilmiş');
  alert.mockRestore();
});

it('istek çakışmasında ikinci belge açılmaz, hastanın dosyası önerilir', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  const post = jest.fn(async () => { throw new ApiError('istek', 400, 'Çakışma', 'istek_cakismasi'); });
  const { onSaved, onOpenFile, screen } = setup(post);
  await kaydet(screen);
  await waitFor(() => expect(alert).toHaveBeenCalled());
  expect(onSaved).not.toHaveBeenCalled();
  const buttons = alert.mock.calls[0][2] as { text: string; onPress?: () => void }[];
  buttons.find((b) => b.text === 'Hastanın dosyasını aç')!.onPress!();
  expect(onOpenFile).toHaveBeenCalled();
  alert.mockRestore();
});

it('hemşire yanıtı onaya gider, hasta dosyası açılmaz', async () => {
  const { onSaved, onPending, onOpenFile, screen } = setup(jest.fn(async () => ({ durum: 'bekliyor', bekleyen_id: 5, doktor: 'Demo Doktor' })));
  await kaydet(screen);
  await waitFor(() => expect(onPending).toHaveBeenCalledWith({ durum: 'bekliyor', bekleyen_id: 5, doktor: 'Demo Doktor' }));
  expect(onSaved).not.toHaveBeenCalled(); expect(onOpenFile).not.toHaveBeenCalled();
});
