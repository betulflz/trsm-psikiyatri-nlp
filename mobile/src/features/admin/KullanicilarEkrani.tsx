import { View, Alert } from 'react-native';
import { useState } from 'react';
import { useAuth } from '@/auth/AuthProvider';
import { FormField, Button, SegmentedControl } from '@/ui';
import { describeError } from '@/api/errors';
import { useKullaniciKarari, useKullanicilar } from '@/api/hooks';
import type { Rol } from '@/lib/roleTabs';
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
        <>
          <BekleyenBolumu users={query.data.kullanicilar.filter((u) => u.durum === 'bekliyor')} />
          {query.data.kullanicilar
            .filter((u) => u.durum !== 'bekliyor')
            .map((user) => (
              <KullaniciSatiri key={user.id} user={user} client={client} />
            ))}
        </>
      )}
    </Screen>
  );
}

const ROL_SECENEKLERI: { value: Rol; label: string }[] = [
  { value: 'doktor', label: 'Doktor' },
  { value: 'hemsire', label: 'Hemşire' },
  { value: 'admin', label: 'Admin' },
];

function BekleyenBolumu({ users }: { users: Kullanici[] }) {
  if (users.length === 0) return null;
  return (
    <View style={{ gap: 10 }}>
      <Text variant="heading">{`Onay bekleyenler (${users.length})`}</Text>
      {users.map((user) => (
        <BekleyenSatiri key={user.id} user={user} />
      ))}
    </View>
  );
}

function BekleyenSatiri({ user }: { user: Kullanici }) {
  const { colors } = useTheme();
  const karar = useKullaniciKarari();
  const istenen: Rol = user.rol_talebi === 'hemsire' ? 'hemsire' : 'doktor';
  const [rol, setRol] = useState<Rol>(istenen);
  const [hata, setHata] = useState<string | null>(null);
  const [calisiyor, setCalisiyor] = useState(false);
  async function run(islem: () => Promise<void>) {
    setHata(null);
    setCalisiyor(true);
    try {
      await islem();
    } catch (error) {
      setHata(describeError(error).message);
    } finally {
      setCalisiyor(false);
    }
  }
  return (
    <Card style={{ gap: 10 }}>
      <View style={{ gap: 2 }}>
        <Text variant="body" weight={700}>
          {user.ad_soyad}
        </Text>
        {user.google_eposta ? (
          <Text variant="mono" color="inkMuted">
            {user.google_eposta}
          </Text>
        ) : null}
        <Text variant="label" weight={500} color="inkMuted">
          {`İstenen rol: ${ROL_ADI[istenen]}`}
        </Text>
      </View>
      <SegmentedControl<Rol> value={rol} onChange={setRol} options={ROL_SECENEKLERI} />
      {hata && (
        <Text variant="bodySmall" style={{ color: colors.danger }}>
          {hata}
        </Text>
      )}
      <Button title="Onayla" onPress={() => void run(() => karar.onayla(user.id, rol))} loading={calisiyor} />
      <Button
        title="Reddet"
        variant="ghost"
        onPress={() =>
          Alert.alert('Başvuruyu reddet', `${user.ad_soyad} için başvuru reddedilecek. Bu işlem geri alınamaz.`, [
            { text: 'Vazgeç', style: 'cancel' },
            { text: 'Reddet', style: 'destructive', onPress: () => void run(() => karar.reddet(user.id)) },
          ])
        }
        disabled={calisiyor}
      />
    </Card>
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
              {user.durum === 'reddedildi' && <Chip label="Reddedildi" tone="danger" />}
              <Text variant="label" weight={500} color="inkMuted">
                {user.google_bagli ? 'Google bağlı' : 'Google yok'}
              </Text>
            </View>
          </View>
          {user.rol === 'doktor' && <><FormField label="Randevudaki adı" value={appointmentName} onChangeText={setAppointmentName} /><Button title="Randevu adını kaydet" onPress={() => { void saveName(); }} /></>}
          <Button title="Oturumu kapat" variant="ghost" onPress={() => { void closeSession(); }} />
        </Card>;
}
