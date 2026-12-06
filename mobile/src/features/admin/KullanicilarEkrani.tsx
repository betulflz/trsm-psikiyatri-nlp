import { View, Alert } from 'react-native';
import { useState } from 'react';
import { useAuth } from '@/auth/AuthProvider';
import { FormField, Button, SegmentedControl } from '@/ui';
import { describeError } from '@/api/errors';
import { useKullaniciKarari, useKullaniciYonetimi, useKullanicilar } from '@/api/hooks';
import type { Rol } from '@/lib/roleTabs';
import type { Kullanici } from '@/api/types';
import { initials } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { Card, Chip, ErrorState, Screen, Skeleton, Text } from '@/ui';

const ROL_ADI = { doktor: 'Doktor', hemsire: 'Hemşire', admin: 'Admin' } as const;

export function KullanicilarEkrani() {
  const { client, user: me } = useAuth();
  const query = useKullanicilar();
  return (
    <Screen refreshing={query.isRefetching} onRefresh={() => query.refetch()}>
      <Text variant="title">Kullanıcılar</Text>
      <Text variant="bodySmall" color="inkMuted">
        Hesapları yönetin: rol değiştirin, geçici şifre verin, oturumları kapatın ya da hesabı kapatın.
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
              <KullaniciSatiri key={user.id} user={user} client={client} benMi={me?.id === user.id} />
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

type Panel = 'rol' | 'sifre' | null;

function KullaniciSatiri({ user, client, benMi }: { user: Kullanici; client: any; benMi: boolean }) {
  const { colors } = useTheme();
  const yonetim = useKullaniciYonetimi();
  const [appointmentName, setAppointmentName] = useState(user.randevu_adi ?? '');
  const [panel, setPanel] = useState<Panel>(null);
  const [yeniRol, setYeniRol] = useState<Rol>(user.rol);
  const [yeniSifre, setYeniSifre] = useState('');
  const [calisiyor, setCalisiyor] = useState(false);
  const [hata, setHata] = useState<string | null>(null);
  const [bilgi, setBilgi] = useState<string | null>(null);

  async function run(islem: () => Promise<void>, basari?: string) {
    setHata(null);
    setBilgi(null);
    setCalisiyor(true);
    try {
      await islem();
      if (basari) setBilgi(basari);
    } catch (error) {
      setHata(describeError(error).message);
    } finally {
      setCalisiyor(false);
    }
  }
  function sor(baslik: string, metin: string, dugme: string, islem: () => Promise<void>, basari: string) {
    Alert.alert(baslik, metin, [
      { text: 'Vazgeç', style: 'cancel' },
      { text: dugme, style: 'destructive', onPress: () => void run(islem, basari) },
    ]);
  }
  async function saveName() {
    await run(async () => {
      await client.put(`/api/m/kullanicilar/${user.id}/randevu-adi`, { randevu_adi: appointmentName });
    }, 'Randevu adı güncellendi.');
  }
  const aktif = user.durum === 'aktif' || user.durum === undefined;
  const sifreUygun = yeniSifre.length >= 8;
  return (
    <Card style={{ gap: 10 }}>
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
          {user.durum === 'kapali' && <Chip label="Kapalı" tone="danger" />}
          <Text variant="label" weight={500} color="inkMuted">
            {user.google_bagli ? 'Google bağlı' : 'Google yok'}
          </Text>
        </View>
      </View>

      {benMi && (
        <Text variant="label" color="inkMuted">
          Bu sizin hesabınız. Şifrenizi Ayarlar ekranından değiştirebilirsiniz.
        </Text>
      )}

      {aktif && user.rol === 'doktor' && (
        <>
          <FormField label="Randevudaki adı" value={appointmentName} onChangeText={setAppointmentName} />
          <Button title="Randevu adını kaydet" onPress={() => void saveName()} disabled={calisiyor} />
        </>
      )}

      {!benMi && user.durum === 'reddedildi' && (
        <Button
          title="Beklemeye geri al"
          variant="ghost"
          loading={calisiyor}
          onPress={() => void run(() => yonetim.durumDegistir(user.id, 'bekliyor'))}
        />
      )}
      {!benMi && user.durum === 'kapali' && (
        <Button
          title="Hesabı yeniden aç"
          variant="ghost"
          loading={calisiyor}
          onPress={() => void run(() => yonetim.durumDegistir(user.id, 'aktif'))}
        />
      )}

      {!benMi && aktif && (
        <>
          <Button title="Rolü değiştir" variant="ghost" onPress={() => setPanel(panel === 'rol' ? null : 'rol')} />
          {panel === 'rol' && (
            <View style={{ gap: 8 }}>
              <SegmentedControl<Rol> value={yeniRol} onChange={setYeniRol} options={ROL_SECENEKLERI} />
              <Button
                title="Rolü kaydet"
                disabled={yeniRol === user.rol || calisiyor}
                onPress={() =>
                  sor(
                    'Rolü değiştir',
                    `${user.ad_soyad} artık ${ROL_ADI[yeniRol]} olacak ve oturumu kapanacak.`,
                    'Değiştir',
                    async () => {
                      await yonetim.rolDegistir(user.id, yeniRol);
                      setPanel(null);
                    },
                    'Rol güncellendi.',
                  )
                }
              />
            </View>
          )}
          <Button title="Şifre sıfırla" variant="ghost" onPress={() => setPanel(panel === 'sifre' ? null : 'sifre')} />
          {panel === 'sifre' && (
            <View style={{ gap: 8 }}>
              <FormField
                label="Geçici şifre (en az 8 karakter)"
                value={yeniSifre}
                onChangeText={setYeniSifre}
                autoCapitalize="none"
                autoCorrect={false}
              />
              <Button
                title="Şifreyi belirle"
                disabled={!sifreUygun || calisiyor}
                onPress={() =>
                  sor(
                    'Şifreyi sıfırla',
                    `${user.ad_soyad} için yeni şifre belirlenecek ve oturumu kapanacak. Şifreyi kullanıcıya siz iletin.`,
                    'Belirle',
                    async () => {
                      await yonetim.sifreSifirla(user.id, yeniSifre);
                      setYeniSifre('');
                      setPanel(null);
                    },
                    'Şifre güncellendi.',
                  )
                }
              />
            </View>
          )}
          <Button
            title="Oturumu kapat"
            variant="ghost"
            disabled={calisiyor}
            onPress={() => sor('Oturumu kapat', `${user.ad_soyad} bütün cihazlardan çıkış yapacak.`, 'Kapat', () => yonetim.oturumuKapat(user.id), 'Oturum kapatıldı.')}
          />
          <Button
            title="Hesabı kapat"
            variant="ghost"
            disabled={calisiyor}
            onPress={() =>
              sor(
                'Hesabı kapat',
                `${user.ad_soyad} artık giriş yapamayacak. Hesabı daha sonra yeniden açabilirsiniz.`,
                'Hesabı kapat',
                () => yonetim.durumDegistir(user.id, 'kapali'),
                'Hesap kapatıldı.',
              )
            }
          />
        </>
      )}

      {hata && (
        <Text variant="bodySmall" style={{ color: colors.danger }}>
          {hata}
        </Text>
      )}
      {bilgi && (
        <Text variant="bodySmall" color="primary">
          {bilgi}
        </Text>
      )}
    </Card>
  );
}
