import { Pressable, View } from 'react-native';
import { useGelenKutusu } from '@/api/hooks';
import { Text } from '@/ui';

export function GelenKutusuEkrani({ onOpen }: { onOpen: (id: number) => void }) {
  const q = useGelenKutusu();
  if (q.isLoading) return <Text>Yükleniyor…</Text>;
  if (!q.data?.length) return <Text>Bekleyen rapor yok.</Text>;
  return <View style={{ gap: 10 }}>{q.data.map((r) => <Pressable key={r.id} onPress={() => onOpen(r.id)} style={{ padding: 12 }}>
    <Text>{r.hasta_adi}</Text><Text>{r.form_kodu} · {r.sayfa_sayisi} sayfa</Text>
  </Pressable>)}</View>;
}
