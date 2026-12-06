import { router, useLocalSearchParams } from 'expo-router';
import { Check, ChevronLeft } from 'lucide-react-native';
import { useEffect, useState } from 'react';
import { Alert, Pressable, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ApiError } from '@/api/errors';
import type { BekleyenRapor } from '@/api/types';
import { useAuth } from '@/auth/AuthProvider';
import { DateField } from '@/features/yeni-hasta/DateField';
import { formatDateTime } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { radius } from '@/theme/tokens';
import { Button, Card, Chip, ErrorState, FormField, Screen, Skeleton, Text } from '@/ui';

export function BekleyenRaporEkrani({ id: propId }: { id?: number }) {
  const { colors } = useTheme();
  const params = useLocalSearchParams<{ id: string }>();
  const id = propId ?? Number(params.id);
  const { client } = useAuth();
  const [item, setItem] = useState<BekleyenRapor | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  const [pages, setPages] = useState<string[]>([]);
  const [code, setCode] = useState('');
  const [reportDate, setReportDate] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setItem(null);
    setLoadError(null);
    client
      .get<BekleyenRapor>(`/api/m/gelen-kutusu/${id}`)
      .then((r) => {
        if (cancelled) return;
        setItem(r);
        setPages(r.sayfalar);
        setCode(r.form_kodu);
        setReportDate(r.rapor_tarihi);
      })
      .catch((error) => {
        if (!cancelled) setLoadError(error);
      });
    return () => {
      cancelled = true;
    };
  }, [client, id, attempt]);

  async function approve() {
    setBusy(true);
    try {
      await client.post(`/api/m/gelen-kutusu/${id}/onayla`, { form_kodu: code, rapor_tarihi: reportDate, sayfalar: pages, kimlik_onayi: true });
      router.back();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        Alert.alert('Rapor karara bağlandı', 'Bu rapor için zaten karar verilmiş.');
        router.back();
      } else Alert.alert('Onaylanamadı', 'Rapor kaydedilemedi.');
    } finally {
      setBusy(false);
    }
  }

  function reject() {
    Alert.alert('Raporu reddet', 'Rapor silinecek. Emin misiniz?', [
      { text: 'Vazgeç', style: 'cancel' },
      {
        text: 'Reddet',
        style: 'destructive',
        onPress: () => {
          void client
            .post(`/api/m/gelen-kutusu/${id}/reddet`, {})
            .then(() => router.back())
            .catch(() => Alert.alert('Reddedilemedi', 'Rapor reddedilemedi. Tekrar deneyin.'));
        },
      },
    ]);
  }

  const back = (
    <Pressable accessibilityRole="button" accessibilityLabel="Geri" onPress={() => router.back()} hitSlop={8} style={{ flexDirection: 'row', alignItems: 'center', gap: 2 }}>
      <ChevronLeft size={20} color={colors.primary} />
      <Text variant="label" color="primary">
        Gelen kutusu
      </Text>
    </Pressable>
  );

  if (!item) {
    return (
      <Screen>
        {back}
        {loadError ? (
          <ErrorState error={loadError} onRetry={() => setAttempt((n) => n + 1)} />
        ) : (
          <View style={{ gap: 10 }}>
            <Skeleton height={60} radius={radius.card} />
            <Skeleton height={180} radius={radius.card} />
          </View>
        )}
      </Screen>
    );
  }

  const meta = [item.gonderen ? `Gönderen: ${item.gonderen}` : '', formatDateTime(item.gonderme_zamani)].filter(Boolean).join(' · ');
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <Screen bottomSpace={16}>
        {back}
        <View style={{ gap: 6 }}>
          <Text variant="title">{item.hasta_adi}</Text>
          <Chip label={item.form_adi ?? item.form_kodu} tone="primary" />
          {meta ? (
            <Text variant="bodySmall" color="inkMuted">
              {meta}
            </Text>
          ) : null}
        </View>
        <Card style={{ gap: 12 }}>
          <FormField label="Form kodu" value={code} onChangeText={setCode} autoCapitalize="characters" autoCorrect={false} />
          <DateField label="Rapor tarihi" value={reportDate} onChange={setReportDate} />
        </Card>
        {pages.map((page, i) => (
          <Card key={i}>
            <FormField
              label={`Sayfa ${i + 1} / ${pages.length}`}
              multiline
              value={page}
              onChangeText={(v) => setPages((old) => old.map((x, n) => (n === i ? v : x)))}
              style={{ minHeight: 140, textAlignVertical: 'top' }}
            />
          </Card>
        ))}
      </Screen>
      <SafeAreaView edges={['bottom']} style={{ backgroundColor: colors.bg, borderTopWidth: 1, borderTopColor: colors.line, paddingHorizontal: 16, paddingTop: 10, gap: 8 }}>
        <Pressable
          accessibilityRole="checkbox"
          accessibilityState={{ checked: consent }}
          accessibilityLabel="Kimlik bilgisi kalmadığını onayla"
          onPress={() => setConsent((x) => !x)}
          style={{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 4 }}
        >
          <View
            style={{
              width: 24, height: 24, borderRadius: 7, borderWidth: 2, alignItems: 'center', justifyContent: 'center',
              borderColor: consent ? colors.primary : colors.line, backgroundColor: consent ? colors.primary : 'transparent',
            }}
          >
            {consent ? <Check size={16} color="#FFFFFF" strokeWidth={3} /> : null}
          </View>
          <Text variant="body" style={{ flex: 1 }}>
            Kimlik bilgisi kalmadığını onayla
          </Text>
        </Pressable>
        <Button title="Onayla ve kaydet" disabled={!consent} loading={busy} onPress={() => void approve()} />
        <Button title="Reddet" variant="ghost" onPress={reject} />
      </SafeAreaView>
    </View>
  );
}
