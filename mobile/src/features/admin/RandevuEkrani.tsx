import * as DocumentPicker from 'expo-document-picker';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import { useCallback, useEffect, useState } from 'react';
import { Alert, View } from 'react-native';
import { ApiError } from '@/api/errors';
import { useAuth } from '@/auth/AuthProvider';
import { useTheme } from '@/theme/ThemeProvider';
import { radius } from '@/theme/tokens';
import { Button, Card, Chip, EmptyState, ErrorState, Screen, Skeleton, Text } from '@/ui';

type Summary = { eklenen: number; taninmayan_doktor: number; bos_satir: number; hatali_tarih: number; eslesen_hasta: number; elle_inceleme_gerekli?: number; bulunan_sutunlar: Record<string, string> };
type Unassigned = { id: number; ad: string; dogum_tarihi: string | null; bekleyen_rapor: number };
type Doctor = { id: number; ad_soyad: string };

export function RandevuEkrani() {
  const { client } = useAuth();
  const { colors } = useTheme();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState('');
  const [uploading, setUploading] = useState(false);
  const [rows, setRows] = useState<Unassigned[] | null>(null);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      const [p, d] = await Promise.all([client.get<{ hastalar: Unassigned[] }>('/api/m/atanmamis'), client.get<{ doktorlar: Doctor[] }>('/api/m/doktorlar')]);
      setRows(p.hastalar);
      setDoctors(d.doktorlar);
    } catch (e) {
      setLoadError(e);
    }
  }, [client]);

  useEffect(() => {
    void load();
  }, [load]);

  async function pick() {
    const picked = await DocumentPicker.getDocumentAsync({ type: ['text/csv', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'text/plain'], copyToCacheDirectory: true });
    if (picked.canceled) return;
    const asset = picked.assets[0];
    const form = new FormData();
    form.append('dosya', { uri: asset.uri, name: asset.name, type: asset.mimeType ?? 'text/csv' } as any);
    setUploading(true);
    try {
      setSummary(await client.upload<Summary>('/api/m/randevular', form));
      setError('');
      void load();
    } catch (e) {
      if (e instanceof ApiError && e.kod === 'baslik_bulunamadi') {
        const candidates = (e.extra?.adaylar as string[] | undefined) ?? [];
        const missing = (e.extra?.eksik as string[] | undefined) ?? [];
        setError(`Tanınan başlıklar: ${candidates.join(', ')}; Eksik: ${missing.join(', ')}`);
      } else setError(e instanceof Error ? e.message : 'Dosya yüklenemedi.');
    } finally {
      setUploading(false);
    }
  }

  async function downloadTemplate() {
    try {
      const csv = await client.getText('/api/m/randevular/sablon?bicim=csv');
      const uri = `${FileSystem.cacheDirectory}randevu_sablonu.csv`;
      await FileSystem.writeAsStringAsync(uri, csv, { encoding: FileSystem.EncodingType.UTF8 });
      await Sharing.shareAsync(uri, { mimeType: 'text/csv', dialogTitle: 'Randevu şablonu' });
    } catch {
      Alert.alert('Şablon indirilemedi', 'Lütfen tekrar deneyin.');
    }
  }

  async function assign(patient: Unassigned, doctor: Doctor) {
    try {
      await client.put(`/api/m/hastalar/${patient.id}/doktor`, { doktor_id: doctor.id });
      Alert.alert('Hasta atandı', `${patient.ad} → ${doctor.ad_soyad}`);
      await load();
    } catch {
      Alert.alert('Atama başarısız', 'Hasta atanamadı. Tekrar deneyin.');
    }
  }

  async function refresh() {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  }

  return (
    <Screen refreshing={refreshing} onRefresh={() => void refresh()}>
      <Text variant="title">Randevu listesi</Text>
      <Text variant="bodySmall" color="inkMuted">
        CSV veya Excel dosyası yükleyin. Hastalar ad ve randevu gününe göre doktorlarına atanır.
      </Text>
      <Card style={{ gap: 8 }}>
        <Button title="Dosya seç ve yükle" loading={uploading} onPress={() => void pick()} />
        <Button title="Şablonu indir" variant="ghost" onPress={() => void downloadTemplate()} />
      </Card>
      {error ? (
        <Card>
          <Text variant="bodySmall" style={{ color: colors.danger }}>
            {error}
          </Text>
        </Card>
      ) : null}
      {summary && (
        <Card style={{ gap: 6 }}>
          <Text variant="heading">Son yükleme</Text>
          <Text>{`${summary.eklenen} randevu eklendi`}</Text>
          <Text>{`${summary.taninmayan_doktor} satırda doktor tanınmadı`}</Text>
          <Text>{`${summary.elle_inceleme_gerekli ?? 0} ad için elle inceleme gerekli`}</Text>
          <Text>{`${summary.eslesen_hasta} hasta eşleşti`}</Text>
          {Object.entries(summary.bulunan_sutunlar).map(([k, v]) => (
            <Text key={k} variant="mono" color="inkMuted">{`${k}: ${v}`}</Text>
          ))}
        </Card>
      )}

      <Text variant="heading">Atanmamış hastalar</Text>
      {loadError ? (
        <ErrorState error={loadError} onRetry={() => void load()} />
      ) : rows === null ? (
        <View style={{ gap: 8 }}>
          <Skeleton height={90} radius={radius.card} />
          <Skeleton height={90} radius={radius.card} />
        </View>
      ) : rows.length === 0 ? (
        <EmptyState title="Atanmamış hasta yok" message="Doktoru olmayan hasta bulunmuyor. Randevu listesi yükleyince ya da hemşire yeni hasta açınca burada görünür." />
      ) : (
        rows.map((p) => (
          <Card key={p.id} style={{ gap: 8 }}>
            <View style={{ gap: 2 }}>
              <Text variant="body" weight={700}>
                {p.ad}
              </Text>
              <Text variant="label" weight={500} color="inkMuted">
                {p.dogum_tarihi ?? 'Doğum tarihi yok'}
              </Text>
            </View>
            {p.bekleyen_rapor > 0 ? <Chip label={`${p.bekleyen_rapor} bekleyen rapor`} tone="highlight" /> : null}
            {doctors.map((d) => (
              <Button key={d.id} title={`${d.ad_soyad} ata`} variant="ghost" onPress={() => void assign(p, d)} />
            ))}
          </Card>
        ))
      )}
    </Screen>
  );
}
