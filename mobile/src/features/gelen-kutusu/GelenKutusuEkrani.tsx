import { ChevronRight, Inbox } from 'lucide-react-native';
import { View } from 'react-native';
import { useGelenKutusu } from '@/api/hooks';
import { formatDateTime } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { radius } from '@/theme/tokens';
import { EmptyState, ErrorState, PressableScale, Screen, Skeleton, Text } from '@/ui';

export function GelenKutusuEkrani({ onOpen }: { onOpen: (id: number) => void }) {
  const { colors } = useTheme();
  const query = useGelenKutusu();
  return (
    <Screen refreshing={query.isRefetching} onRefresh={() => query.refetch()}>
      <Text variant="title">Gelen kutusu</Text>
      <Text variant="bodySmall" color="inkMuted">
        Onayınızı bekleyen raporlar
      </Text>
      {query.isLoading ? (
        <View style={{ gap: 8 }}>
          <Skeleton height={74} radius={radius.card} />
          <Skeleton height={74} radius={radius.card} />
        </View>
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : !query.data?.length ? (
        <EmptyState
          icon={<Inbox size={36} color={colors.inkMuted} strokeWidth={1.8} />}
          title="Bekleyen rapor yok"
          message="Hemşire raporu gönderip hastanıza doktor atandığında burada görünür. Aşağı çekerek yenileyebilirsiniz."
        />
      ) : (
        query.data.map((rapor) => {
          const tur = rapor.form_adi ?? rapor.form_kodu;
          const kimden = [rapor.gonderen, formatDateTime(rapor.gonderme_zamani)].filter(Boolean).join(' · ');
          return (
            <PressableScale
              key={rapor.id}
              accessibilityLabel={`${rapor.hasta_adi} raporunu aç`}
              onPress={() => onOpen(rapor.id)}
              style={{ flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: colors.surface, borderRadius: radius.card, padding: 14 }}
            >
              <View style={{ width: 5, alignSelf: 'stretch', borderRadius: 3, backgroundColor: colors.primary }} />
              <View style={{ flex: 1, gap: 2 }}>
                <Text variant="body" weight={700} numberOfLines={1}>
                  {rapor.hasta_adi}
                </Text>
                <Text variant="bodySmall" color="inkMuted">{`${tur} · ${rapor.sayfa_sayisi} sayfa`}</Text>
                {kimden ? (
                  <Text variant="label" weight={500} color="inkMuted">
                    {kimden}
                  </Text>
                ) : null}
              </View>
              <ChevronRight size={20} color={colors.inkMuted} />
            </PressableScale>
          );
        })
      )}
    </Screen>
  );
}
