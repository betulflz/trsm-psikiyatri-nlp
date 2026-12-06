import { useState } from 'react';
import { Alert, View } from 'react-native';
import { router } from 'expo-router';
import { Check } from 'lucide-react-native';
import { describeError } from '@/api/errors';
import { useDoktorlar } from '@/api/hooks';
import { useAuth } from '@/auth/AuthProvider';
import { useTheme } from '@/theme/ThemeProvider';
import { Button, Card, ErrorState, PressableScale, Skeleton, Text } from '@/ui';

export function DoktorDegistir({ hastaId }: { hastaId: number }) {
  const { client, user } = useAuth();
  const { colors } = useTheme();
  const query = useDoktorlar();
  const [chosen, setChosen] = useState<number | null>(null);
  const [calisiyor, setCalisiyor] = useState(false);
  const [hata, setHata] = useState<string | null>(null);
  // Kendine devredilemez: listede yalnız diğer doktorlar görünür.
  const doktorlar = (query.data ?? []).filter((d) => d.id !== user?.id);
  const secilen = doktorlar.find((d) => d.id === chosen);

  async function devret() {
    if (!secilen) return;
    setHata(null);
    setCalisiyor(true);
    try {
      await client.put(`/api/m/hastalar/${hastaId}/doktor`, { doktor_id: secilen.id });
      Alert.alert('Hasta devredildi', `${secilen.ad_soyad} artık bu hastayı görecek.`);
      router.back();
    } catch (error) {
      setHata(describeError(error).message);
    } finally {
      setCalisiyor(false);
    }
  }
  function onayla() {
    if (!secilen) return;
    Alert.alert('Doktoru değiştir', `${secilen.ad_soyad} adlı doktora devredilecek. Devredince bu hastayı göremeyeceksiniz.`, [
      { text: 'Vazgeç', style: 'cancel' },
      { text: 'Devret', style: 'destructive', onPress: () => void devret() },
    ]);
  }

  return (
    <Card style={{ gap: 10 }}>
      <Text variant="heading">Doktoru değiştir</Text>
      {query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : query.isPending ? (
        <Skeleton height={96} radius={14} />
      ) : doktorlar.length === 0 ? (
        <Text variant="bodySmall" color="inkMuted">
          Devredilebilecek başka aktif doktor yok.
        </Text>
      ) : (
        <View style={{ gap: 6 }} accessibilityRole="radiogroup">
          {doktorlar.map((d) => {
            const secili = chosen === d.id;
            return (
              <PressableScale
                key={d.id}
                accessibilityLabel={`${d.ad_soyad}${secili ? ', seçili' : ''}`}
                onPress={() => setChosen(d.id)}
                style={{
                  flexDirection: 'row',
                  alignItems: 'center',
                  gap: 10,
                  padding: 12,
                  borderRadius: 14,
                  borderWidth: 1,
                  borderColor: secili ? colors.primary : colors.line,
                  backgroundColor: secili ? colors.primarySoft : 'transparent',
                }}
              >
                <View style={{ flex: 1 }}>
                  <Text variant="body" weight={secili ? 700 : 500}>
                    {d.ad_soyad}
                  </Text>
                </View>
                {secili && <Check size={18} color={colors.primary} strokeWidth={3} />}
              </PressableScale>
            );
          })}
        </View>
      )}
      {hata && (
        <Text variant="bodySmall" style={{ color: colors.danger }}>
          {hata}
        </Text>
      )}
      <Button title="Doktora devret" disabled={!secilen} loading={calisiyor} onPress={onayla} />
    </Card>
  );
}
