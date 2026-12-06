import { useState } from 'react';
import { View } from 'react-native';
import type { ApiClient } from '@/api/client';
import { ApiError } from '@/api/errors';
import { Button, FormField, Text } from '@/ui';
import type { SeciliHasta } from './HastaSecAdimi';

type Props = { client: ApiClient; onSelect: (h: SeciliHasta) => void };
export function HastaBulFormu({ client, onSelect }: Props) {
  const [ad, setAd] = useState(''); const [dogum, setDogum] = useState(''); const [busy, setBusy] = useState(false); const [message, setMessage] = useState('');
  async function find() {
    if (busy) return; setBusy(true); setMessage('');
    try {
      const result = await client.post<any>('/api/m/hastalar/bul', { ad_soyad: ad, dogum_tarihi: dogum });
      if (!result.bulundu) setMessage('Bu bilgilerle hasta bulunamadı. Bilgileri kontrol edin ya da yeni hasta kaydedin.');
      else onSelect({ id: result.hasta.id, ad: result.hasta.ad });
    } catch (e) {
      setMessage(e instanceof ApiError && e.status === 429 ? 'Çok fazla arama yaptınız. Birkaç dakika sonra tekrar deneyin.' : 'Hasta aranamadı.');
    } finally { setBusy(false); }
  }
  return <View style={{ gap: 10 }}><Text variant="body">Hasta bul</Text>
    <FormField label="Ad soyad" value={ad} onChangeText={setAd} />
    <FormField label="Doğum tarihi (YYYY-AA-GG)" value={dogum} onChangeText={setDogum} />
    {message ? <Text variant="bodySmall">{message}</Text> : null}
    <Button title="Bul" onPress={() => { void find(); }} disabled={!ad.trim() || !dogum.trim() || busy} />
  </View>;
}
