import { useRouter } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { describeError } from '@/api/errors';
import { useAuth } from '@/auth/AuthProvider';
import type { GoogleSonuc } from '@/auth/google';
import { useTheme } from '@/theme/ThemeProvider';
import { Button, Card, FormField, Logo, SegmentedControl, Text } from '@/ui';
import { sonucMesaji } from './mesajlar';

type Rol = 'doktor' | 'hemsire';
const ROL_SECENEKLERI: { value: Rol | ''; label: string }[] = [
  { value: 'doktor', label: 'Doktor' },
  { value: 'hemsire', label: 'Hemşire' },
];

export function KayitEkrani() {
  const { colors } = useTheme();
  const router = useRouter();
  const { registerWithGoogle } = useAuth();
  const [adSoyad, setAdSoyad] = useState('');
  const [rol, setRol] = useState<Rol | ''>('');
  const [yukleniyor, setYukleniyor] = useState(false);
  const [sonuc, setSonuc] = useState<GoogleSonuc | null>(null);
  const [hata, setHata] = useState<string | null>(null);

  const secilenRol: Rol | null = rol === '' ? null : rol;
  const gecerli = adSoyad.trim().length >= 2 && secilenRol !== null;

  async function devam() {
    if (!gecerli || secilenRol === null) return;
    setHata(null);
    setSonuc(null);
    setYukleniyor(true);
    try {
      setSonuc(await registerWithGoogle(adSoyad.trim(), secilenRol));
    } catch (error) {
      setHata(describeError(error).message);
    } finally {
      setYukleniyor(false);
    }
  }

  const mesaj = sonuc ? sonucMesaji(sonuc) : null;
  const tamamlandi = sonuc === 'kayit_alindi';
  const tonRengi = mesaj?.ton === 'hata' ? colors.danger : colors.ink;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.deep }}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1, justifyContent: 'center', padding: 24 }}>
        <View style={{ gap: 10, marginBottom: 24 }}>
          <Logo size={48} />
          <Text variant="title" color="onDeep">
            Google ile kayıt ol
          </Text>
          <Text variant="body" color="onDeep" style={{ opacity: 0.7 }}>
            Başvurunuz yönetici onayından sonra etkinleşir.
          </Text>
        </View>

        <Card style={{ gap: 14 }}>
          {tamamlandi && mesaj ? (
            <View style={{ gap: 10 }}>
              <Text variant="title">{mesaj.baslik}</Text>
              <Text variant="body" color="inkMuted">
                {mesaj.metin}
              </Text>
              <Button title="Giriş ekranına dön" onPress={() => router.replace('/giris')} />
            </View>
          ) : (
            <>
              <FormField label="Ad soyad" value={adSoyad} onChangeText={setAdSoyad} autoCapitalize="words" textContentType="name" />
              <View style={{ gap: 6 }}>
                <Text variant="label" color="inkMuted">
                  İstediğiniz rol
                </Text>
                <SegmentedControl<Rol | ''> value={rol} onChange={setRol} options={ROL_SECENEKLERI} />
              </View>
              {mesaj && (
                <View style={{ gap: 2 }}>
                  <Text variant="body" weight={700} style={{ color: tonRengi }}>
                    {mesaj.baslik}
                  </Text>
                  <Text variant="bodySmall" color="inkMuted">
                    {mesaj.metin}
                  </Text>
                </View>
              )}
              {hata && (
                <Text variant="bodySmall" style={{ color: colors.danger }}>
                  {hata}
                </Text>
              )}
              <Button title="Google ile devam et" onPress={() => void devam()} loading={yukleniyor} disabled={!gecerli} />
              <Button title="Geri dön" variant="ghost" onPress={() => router.back()} />
            </>
          )}
        </Card>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
