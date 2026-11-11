import { router } from 'expo-router';
import { ChevronLeft } from 'lucide-react-native';
import { Pressable, ScrollView, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useBelge } from '@/api/hooks';
import type { BelgeDetayi } from '@/api/types';
import { turBasligi } from '@/features/yeni-hasta/rapor';
import { formatDate } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { Card, Chip, ErrorState, Skeleton, Text } from '@/ui';

export function kaynakEtiketi(kaynak: BelgeDetayi['kaynak']): string {
  return kaynak === 'mobil' ? 'mobil' : 'arşiv';
}

export function belgeTarihi(tarih: string | null): string {
  if (!tarih) return 'Tarihsiz';
  return /^\d{4}-\d{2}-\d{2}$/.test(tarih) ? formatDate(tarih) : tarih;
}

export function BelgeIcerigi({ belge }: { belge: BelgeDetayi }) {
  return (
    <View style={{ gap: 14 }}>
      <View style={{ gap: 6 }}>
        <Text variant="heading" weight={800}>{turBasligi(belge.form_kodu, belge.form_adi)}</Text>
        <View style={{ flexDirection: 'row', gap: 8, alignItems: 'center' }}>
          <Text variant="bodySmall" color="inkMuted">{belgeTarihi(belge.tarih)}</Text>
          <Chip label={kaynakEtiketi(belge.kaynak)} tone={belge.kaynak === 'mobil' ? 'primary' : 'neutral'} />
        </View>
      </View>
      {belge.sayfalar.map((sayfa) => (
        <Card key={sayfa.sayfa_no} style={{ gap: 6 }}>
          <Text variant="label" color="inkMuted">{`Sayfa ${sayfa.sayfa_no}`}</Text>
          <Text selectable variant="mono">{sayfa.metin || 'Bu sayfada metin yok.'}</Text>
        </Card>
      ))}
    </View>
  );
}

export function BelgeEkrani({ id }: { id: number }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const belge = useBelge(id);
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <ScrollView contentContainerStyle={{ paddingTop: insets.top + 6, paddingHorizontal: 16, paddingBottom: insets.bottom + 40, gap: 14 }}>
        <Pressable accessibilityLabel="Geri" onPress={() => router.back()} hitSlop={12} style={{ flexDirection: 'row', alignItems: 'center' }}>
          <ChevronLeft size={20} color={colors.ink} />
          <Text variant="bodySmall" color="inkMuted">Hasta dosyası</Text>
        </Pressable>
        {belge.isError ? (
          <ErrorState error={belge.error} onRetry={() => belge.refetch()} />
        ) : belge.data ? (
          <BelgeIcerigi belge={belge.data} />
        ) : (
          <View style={{ gap: 10 }}>
            <Skeleton height={40} width="70%" />
            <Skeleton height={160} radius={18} />
          </View>
        )}
      </ScrollView>
    </View>
  );
}
