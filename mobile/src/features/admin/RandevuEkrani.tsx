import { useState } from 'react';
import { Alert, View } from 'react-native';
import * as DocumentPicker from 'expo-document-picker';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import { useAuth } from '@/auth/AuthProvider';
import { ApiError } from '@/api/errors';
import { Button, FormField, Text } from '@/ui';

type Summary = { eklenen: number; taninmayan_doktor: number; bos_satir: number; hatali_tarih: number; eslesen_hasta: number; elle_inceleme_gerekli?: number; bulunan_sutunlar: Record<string,string> };
export function RandevuEkrani() {
  const { client } = useAuth(); const [summary, setSummary] = useState<Summary | null>(null); const [error, setError] = useState('');
  async function pick() {
    const picked = await DocumentPicker.getDocumentAsync({ type: ['text/csv','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','text/plain'], copyToCacheDirectory: true });
    if (picked.canceled) return;
    const asset = picked.assets[0]; const form = new FormData();
    form.append('dosya', { uri: asset.uri, name: asset.name, type: asset.mimeType ?? 'text/csv' } as any);
    try { setSummary(await client.upload<Summary>('/api/m/randevular', form)); setError(''); }
    catch (e) {
      if (e instanceof ApiError && e.kod === 'baslik_bulunamadi') {
        const candidates = (e.extra?.adaylar as string[] | undefined) ?? []; const missing = (e.extra?.eksik as string[] | undefined) ?? [];
        setError(`Tanınan başlıklar: ${candidates.join(', ')}; Eksik: ${missing.join(', ')}`);
      } else setError(e instanceof Error ? e.message : 'Dosya yüklenemedi.');
    }
  }
  async function downloadTemplate() {
    try {
      const csv = await client.getText('/api/m/randevular/sablon?bicim=csv');
      const uri = `${FileSystem.cacheDirectory}randevu_sablonu.csv`;
      await FileSystem.writeAsStringAsync(uri, csv, { encoding: FileSystem.EncodingType.UTF8 });
      await Sharing.shareAsync(uri, { mimeType: 'text/csv', dialogTitle: 'Randevu şablonu' });
    } catch { Alert.alert('Şablon indirilemedi', 'Lütfen tekrar deneyin.'); }
  }
  return <View style={{ gap: 14 }}><Text variant="title">Randevu listesi</Text><Text>CSV veya Excel dosyası yükleyin.</Text>
    <Button title="Dosya seç ve yükle" onPress={() => { void pick(); }} />
    <Button title="Şablonu indir" variant="ghost" onPress={() => { void downloadTemplate(); }} />
    {error ? <Text>{error}</Text> : null}
    {summary && <View style={{ gap: 6 }}><Text>{summary.eklenen} randevu eklendi</Text><Text>{summary.taninmayan_doktor} satırda doktor tanınmadı</Text>
      <Text>{summary.elle_inceleme_gerekli ?? 0} ad için elle inceleme gerekli</Text><Text>{summary.eslesen_hasta} hasta eşleşti</Text>
      {Object.entries(summary.bulunan_sutunlar).map(([k,v]) => <Text key={k}>{k}: {v}</Text>)}
    </View>}
    <Atanmamislar />
  </View>;
}

function Atanmamislar() {
  const { client } = useAuth(); const [rows, setRows] = useState<any[]>([]); const [doctors, setDoctors] = useState<any[]>([]);
  async function load() { const [p,d] = await Promise.all([client.get<any>('/api/m/atanmamis'),client.get<any>('/api/m/doktorlar')]); setRows(p.hastalar); setDoctors(d.doktorlar); }
  async function assign(patient: any, doctorId: number) { try { await client.put(`/api/m/hastalar/${patient.id}/doktor`, { doktor_id: doctorId }); await load(); } catch { Alert.alert('Atama başarısız'); } }
  return <View style={{ gap: 8 }}><Button title="Atanmamış hastaları yenile" variant="ghost" onPress={() => { void load(); }} />
    {rows.map((p) => <View key={p.id}><Text>{p.ad} · {p.dogum_tarihi ?? 'Doğum tarihi yok'} · {p.bekleyen_rapor} bekleyen rapor</Text>
      {doctors.map((d) => <Button key={d.id} title={`${d.ad_soyad} ata`} onPress={() => { void assign(p,d.id); }} />)}</View>)}
  </View>;
}
