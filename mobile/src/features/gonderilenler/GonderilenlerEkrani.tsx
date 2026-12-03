import { View } from 'react-native';
import { useGonderilenler } from '@/api/hooks';
import { formatDateTime } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { radius } from '@/theme/tokens';
import { Card, Chip, EmptyState, ErrorState, Screen, Skeleton, Text } from '@/ui';

const DURUM: Record<string, { etiket: string; ton: 'highlight' | 'accent' | 'danger' }> = {
  bekliyor: { etiket: 'Bekliyor', ton: 'highlight' },
  onaylandi: { etiket: 'Onaylandı', ton: 'accent' },
  reddedildi: { etiket: 'Reddedildi', ton: 'danger' },
};

export function GonderilenlerEkrani() {
  useTheme();
  const query = useGonderilenler();
  return (
    <Screen refreshing={query.isRefetching} onRefresh={() => query.refetch()}>
      <Text variant="title">Gönderilenler</Text>
      <Text variant="bodySmall" color="inkMuted">
        Son 8 saatte doktora gönderdiğiniz raporlar
      </Text>
      {query.isLoading ? (
        <View style={{ gap: 8 }}>
          <Skeleton height={66} radius={radius.card} />
          <Skeleton height={66} radius={radius.card} />
        </View>
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : !query.data?.length ? (
        <EmptyState title="Son 8 saatte gönderilen rapor yok" message="Yeni sekmesinden bir rapor gönderdiğinizde durumu burada izleyebilirsiniz." />
      ) : (
        query.data.map((x) => {
          const durum = DURUM[x.durum];
          return (
            <Card key={x.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text variant="body" weight={700} numberOfLines={1}>
                  {x.hasta_adi}
                </Text>
                <Text variant="label" weight={500} color="inkMuted">
                  {[x.form_kodu, formatDateTime(x.gonderme_zamani)].filter(Boolean).join(' · ')}
                </Text>
              </View>
              <Chip label={durum?.etiket ?? x.durum} tone={durum?.ton ?? 'neutral'} />
            </Card>
          );
        })
      )}
    </Screen>
  );
}
