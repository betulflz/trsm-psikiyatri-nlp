import { useState } from 'react';
import { Alert, View } from 'react-native';
import { router } from 'expo-router';
import { useAuth } from '@/auth/AuthProvider';
import { useQuery } from '@tanstack/react-query';
import { Button, Text } from '@/ui';

export function DoktorDegistir({ hastaId }: { hastaId: number }) {
  const { client } = useAuth(); const [chosen, setChosen] = useState<number | null>(null);
  const q = useQuery({ queryKey: ['doktorlar'], queryFn: async () => (await client.get<{ doktorlar: { id: number; ad_soyad: string }[] }>('/api/m/doktorlar')).doktorlar });
  async function transfer() {
    if (!chosen) return;
    Alert.alert('Doktoru değiştir', 'Devredince bu hastayı göremeyeceksiniz.', [
      { text: 'Vazgeç', style: 'cancel' }, { text: 'Devret', onPress: () => { void client.put(`/api/m/hastalar/${hastaId}/doktor`, { doktor_id: chosen }).then(() => { Alert.alert('Hasta devredildi'); router.back(); }).catch(() => Alert.alert('Devir başarısız')); } },
    ]);
  }
  return <View style={{ gap: 8 }}><Text variant="label">Doktoru değiştir</Text>
    {(q.data ?? []).map((d) => <Button key={d.id} title={chosen === d.id ? `✓ ${d.ad_soyad}` : d.ad_soyad} variant="ghost" onPress={() => setChosen(d.id)} />)}
    <Button title="Doktora devret" disabled={!chosen} onPress={() => { void transfer(); }} />
  </View>;
}
