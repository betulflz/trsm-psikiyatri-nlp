import { useEffect, useState } from 'react';
import { Alert, TextInput, View } from 'react-native';
import { useLocalSearchParams, router } from 'expo-router';
import { useAuth } from '@/auth/AuthProvider';
import { ApiError } from '@/api/errors';
import type { BekleyenRapor } from '@/api/types';
import { Button, FormField, Text } from '@/ui';

export function BekleyenRaporEkrani({ id: propId }: { id?: number }) {
  const params = useLocalSearchParams<{ id: string }>(); const id = propId ?? Number(params.id);
  const { client } = useAuth(); const [item, setItem] = useState<BekleyenRapor | null>(null);
  const [pages, setPages] = useState<string[]>([]); const [code, setCode] = useState(''); const [consent, setConsent] = useState(false);
  const [reportDate, setReportDate] = useState('');
  useEffect(() => { client.get<BekleyenRapor>(`/api/m/gelen-kutusu/${id}`).then((r) => { setItem(r); setPages(r.sayfalar); setCode(r.form_kodu); setReportDate(r.rapor_tarihi); }).catch(() => setItem(null)); }, [client, id]);
  async function approve() {
    try { await client.post(`/api/m/gelen-kutusu/${id}/onayla`, { form_kodu: code, rapor_tarihi: reportDate, sayfalar: pages, kimlik_onayi: true }); router.back(); }
    catch (e) { if (e instanceof ApiError && e.status === 409) { Alert.alert('Rapor karara bağlandı', 'Bu rapor için zaten karar verilmiş.'); router.back(); } else Alert.alert('Onaylanamadı', 'Rapor kaydedilemedi.'); }
  }
  function reject() { Alert.alert('Raporu reddet', 'Rapor silinecek. Emin misiniz?', [{ text: 'Vazgeç', style: 'cancel' }, { text: 'Reddet', style: 'destructive', onPress: () => { void client.post(`/api/m/gelen-kutusu/${id}/reddet`, {}).then(() => router.back()); } }]); }
  if (!item) return <Text>Rapor yükleniyor veya bulunamadı.</Text>;
  return <View style={{ gap: 12 }}><Text>{item.hasta_adi} · {item.form_adi ?? item.form_kodu}</Text>
    <TextInput accessibilityLabel="Form kodu" value={code} onChangeText={setCode} />
    <FormField label="Rapor tarihi (YYYY-AA-GG)" value={reportDate} onChangeText={setReportDate} />
    {pages.map((p, i) => <TextInput key={i} accessibilityLabel={`Sayfa ${i + 1}`} multiline value={p} onChangeText={(v) => setPages((old) => old.map((x, n) => n === i ? v : x))} />)}
    <Button title={consent ? 'Kimlik bilgisi kalmadı ✓' : 'Kimlik bilgisi kalmadığını onayla'} onPress={() => setConsent((x) => !x)} />
    <Button title="Onayla ve kaydet" disabled={!consent} onPress={() => { void approve(); }} />
    <Button title="Reddet" variant="ghost" onPress={reject} />
  </View>;
}
