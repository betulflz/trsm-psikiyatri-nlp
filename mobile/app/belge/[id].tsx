import { useLocalSearchParams } from 'expo-router';
import { RoleGuard } from '@/auth/RoleGuard';
import { BelgeEkrani } from '@/features/dosya-detay/BelgeEkrani';

export default function Belge() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return (
    <RoleGuard allow={['doktor', 'hemsire']}>
      <BelgeEkrani id={Number(id)} />
    </RoleGuard>
  );
}
