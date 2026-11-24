import { View } from 'react-native';
import { useGonderilenler } from '@/api/hooks';
import { Text } from '@/ui';

const DURUM: Record<string, string> = { bekliyor: 'Bekliyor', onaylandi: 'Onaylandı', reddedildi: 'Reddedildi' };
export function GonderilenlerEkrani() {
  const q = useGonderilenler();
  if (q.isLoading) return <Text>Yükleniyor…</Text>;
  if (!q.data?.length) return <Text>Son 8 saatte gönderilen rapor yok.</Text>;
  return <View style={{ gap: 12 }}>{q.data.map((x) => <View key={x.id} style={{ padding: 12 }}>
    <Text>{x.hasta_adi} · {x.form_kodu}</Text><Text>{DURUM[x.durum] ?? x.durum} · {x.gonderme_zamani}</Text>
  </View>)}</View>;
}
