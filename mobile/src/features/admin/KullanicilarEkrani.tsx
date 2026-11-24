import { View, Alert } from 'react-native';
import { useState } from 'react';
import { useAuth } from '@/auth/AuthProvider';
import { FormField, Button } from '@/ui';
import { useKullanicilar } from '@/api/hooks';
import type { Kullanici } from '@/api/types';
import { initials } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { Card, Chip, ErrorState, Screen, Skeleton, Text } from '@/ui';

const ROL_ADI = { doktor: 'Doktor', hemsire: 'Hemşire', admin: 'Admin' } as const;

export function KullanicilarEkrani() {
  const { client } = useAuth();
  const { colors } = useTheme();
  const query = useKullanicilar();
  return (
    <Screen refreshing={query.isRefetching} onRefresh={() => query.refetch()}>
      <Text variant="title">Kullanıcılar</Text>
      <Text variant="bodySmall" color="inkMuted">
        Doktorun randevu listesindeki adını eşleyin veya kullanıcının bütün oturumlarını kapatın.
      </Text>
      {query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : !query.data ? (
        <Skeleton height={200} radius={18} />
      ) : (
        query.data.map((user) => (
          <KullaniciSatiri key={user.id} user={user} client={client} />
      ))
      )}
    </Screen>
  );
}

function KullaniciSatiri({ user, client }: { user: Kullanici; client: any }) {
  const { colors } = useTheme();
  const [appointmentName, setAppointmentName] = useState(user.randevu_adi ?? '');
  async function saveName() { try { await client.put(`/api/m/kullanicilar/${user.id}/randevu-adi`, { randevu_adi: appointmentName }); Alert.alert('Kaydedildi', 'Randevu adı güncellendi.'); } catch { Alert.alert('Kaydedilemedi', 'Randevu adı güncellenemedi.'); } }
  async function closeSession() { try { await client.post(`/api/m/kullanicilar/${user.id}/oturumu-kapat`, {}); Alert.alert('Oturum kapatıldı', user.ad_soyad); } catch { Alert.alert('İşlem başarısız', 'Oturum kapatılamadı.'); } }
  return <Card style={{ gap: 10 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
            <View style={{ width: 42, height: 42, borderRadius: 13, backgroundColor: colors.primarySoft, alignItems: 'center', justifyContent: 'center' }}>
              <Text variant="bodySmall" weight={800} color="primary">
                {initials(user.ad_soyad)}
              </Text>
            </View>
            <View style={{ flex: 1 }}>
              <Text variant="body" weight={700}>
                {user.ad_soyad}
              </Text>
              <Text variant="mono" color="inkMuted">
                {user.kullanici_adi}
              </Text>
            </View>
            <View style={{ alignItems: 'flex-end', gap: 4 }}>
              <Chip label={ROL_ADI[user.rol]} tone="primary" />
              <Text variant="label" weight={500} color="inkMuted">
                {user.google_bagli ? 'Google bağlı' : 'Google yok'}
              </Text>
            </View>
          </View>
          {user.rol === 'doktor' && <><FormField label="Randevudaki adı" value={appointmentName} onChangeText={setAppointmentName} /><Button title="Randevu adını kaydet" onPress={() => { void saveName(); }} /></>}
          <Button title="Oturumu kapat" variant="ghost" onPress={() => { void closeSession(); }} />
        </Card>;
}
