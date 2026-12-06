import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native';
import Animated, { FadeInDown, useAnimatedStyle, useSharedValue, withSequence, withTiming } from 'react-native-reanimated';
import { SafeAreaView } from 'react-native-safe-area-context';
import { describeError } from '@/api/errors';
import { useAuth } from '@/auth/AuthProvider';
import { useTheme } from '@/theme/ThemeProvider';
import { SunucuAdresi } from '@/features/baglanti/SunucuAdresi';
import { Button, FormField, Logo, PressableScale, Text } from '@/ui';
import { sonucMesaji } from '@/features/kayit/mesajlar';
import type { GoogleSonuc } from '@/auth/google';
import { useServerUrl } from '@/api/ServerUrlProvider';

// Demo hesapları yalnızca geliştirme derlemesine girer; üretim paketinde bu require elenir.
const DEMO_ACCOUNTS: typeof import('@/auth/demoAccounts').DEMO_ACCOUNTS = __DEV__
  ? require('@/auth/demoAccounts').DEMO_ACCOUNTS
  : [];

export default function Giris() {
  const { colors } = useTheme();
  const router = useRouter();
  const { login, loginWithGoogle } = useAuth();
  const { url } = useServerUrl();
  const [adresAcik, setAdresAcik] = useState(false);
  const [kullaniciAdi, setKullaniciAdi] = useState('');
  const [sifre, setSifre] = useState('');
  const [hata, setHata] = useState<string | null>(null);
  const [yukleniyor, setYukleniyor] = useState(false);
  const [googleYukleniyor, setGoogleYukleniyor] = useState(false);
  const [googleSonuc, setGoogleSonuc] = useState<GoogleSonuc | null>(null);
  const shake = useSharedValue(0);
  const shakeStyle = useAnimatedStyle(() => ({ transform: [{ translateX: shake.value }] }));

  async function submit(k = kullaniciAdi, s = sifre) {
    setHata(null);
    setYukleniyor(true);
    try {
      await login(k.trim(), s);
    } catch (error) {
      setHata(describeError(error).message);
      shake.value = withSequence(
        withTiming(-10, { duration: 50 }),
        withTiming(10, { duration: 50 }),
        withTiming(-6, { duration: 50 }),
        withTiming(0, { duration: 50 }),
      );
    } finally {
      setYukleniyor(false);
    }
  }

  async function googleIleGir() {
    setHata(null);
    setGoogleSonuc(null);
    setGoogleYukleniyor(true);
    try {
      const sonuc = await loginWithGoogle();
      if (sonuc !== 'tamam') setGoogleSonuc(sonuc);
    } catch (error) {
      setHata(describeError(error).message);
    } finally {
      setGoogleYukleniyor(false);
    }
  }

  const googleMesaji = googleSonuc ? sonucMesaji(googleSonuc) : null;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.deep }}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={{ flex: 1 }}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ flexGrow: 1, justifyContent: 'center', padding: 24 }}
        >
        <Animated.View entering={FadeInDown.duration(500)} style={{ gap: 10, marginBottom: 32 }}>
          <Logo size={60} />
          <Text variant="display" color="onDeep">
            psikord
          </Text>
          <Text variant="body" color="onDeep" style={{ opacity: 0.7 }}>
            TRSM hasta arşivi
          </Text>
        </Animated.View>

        <Animated.View
          entering={FadeInDown.delay(120).duration(500)}
          style={[{ backgroundColor: colors.surface, borderRadius: 22, padding: 18, gap: 14 }, shakeStyle]}
        >
          <FormField
            label="Kullanıcı adı"
            value={kullaniciAdi}
            onChangeText={setKullaniciAdi}
            autoCapitalize="none"
            autoCorrect={false}
            textContentType="username"
          />
          <FormField
            label="Şifre"
            value={sifre}
            onChangeText={setSifre}
            secureTextEntry
            textContentType="password"
            error={hata}
            onSubmitEditing={() => submit()}
          />
          <Button title="Giriş yap" onPress={() => submit()} loading={yukleniyor} disabled={!kullaniciAdi || !sifre} />
          <Button title="Google ile giriş" variant="ghost" onPress={() => void googleIleGir()} loading={googleYukleniyor} />
          {googleMesaji && (
            <View style={{ gap: 2 }}>
              <Text variant="body" weight={700} style={googleMesaji.ton === 'hata' ? { color: colors.danger } : undefined}>
                {googleMesaji.baslik}
              </Text>
              <Text variant="bodySmall" color="inkMuted">
                {googleMesaji.metin}
              </Text>
              {googleSonuc === 'kayitli_degil' && <Button title="Google ile kayıt ol" variant="ghost" onPress={() => router.push('/kayit')} />}
            </View>
          )}
          <PressableScale
            accessibilityLabel="Şifremi unuttum"
            onPress={() =>
              Alert.alert(
                'Şifremi unuttum',
                'Şifreniz e-postayla sıfırlanmaz. Yöneticinize başvurun; yönetici size geçici bir şifre verir ve girişten sonra Ayarlar ekranından kendi şifrenizi belirlersiniz. Hesabınız Google ile bağlıysa Google ile girebilirsiniz.',
              )
            }
            style={{ alignSelf: 'center', padding: 6 }}
          >
            <Text variant="label" color="inkMuted">
              Şifremi unuttum
            </Text>
          </PressableScale>
          <PressableScale accessibilityLabel="Google ile kayıt ol" onPress={() => router.push('/kayit')} style={{ alignSelf: 'center', padding: 6 }}>
            <Text variant="label" color="primary">
              Hesabın yok mu? Google ile kayıt ol
            </Text>
          </PressableScale>
        </Animated.View>

        <Animated.View entering={FadeInDown.delay(180).duration(500)} style={{ marginTop: 16, gap: 10 }}>
          {adresAcik ? (
            <View style={{ backgroundColor: colors.surface, borderRadius: 22, padding: 18 }}>
              <SunucuAdresi onSaved={() => setAdresAcik(false)} />
            </View>
          ) : (
            <PressableScale accessibilityLabel="Sunucu adresini değiştir" onPress={() => setAdresAcik(true)} style={{ alignSelf: 'center', padding: 6 }}>
              <Text variant="label" color="onDeep" style={{ opacity: 0.7 }}>
                {`Sunucu: ${url}  ·  değiştir`}
              </Text>
            </PressableScale>
          )}
        </Animated.View>

        {__DEV__ && (
          <Animated.View entering={FadeInDown.delay(240).duration(500)} style={{ flexDirection: 'row', gap: 8, marginTop: 20, justifyContent: 'center' }}>
            {DEMO_ACCOUNTS.map((account) => (
              <PressableScale
                key={account.rol}
                accessibilityLabel={`${account.etiket} olarak gir`}
                onPress={() => {
                  setKullaniciAdi(account.kullaniciAdi);
                  setSifre(account.sifre);
                  submit(account.kullaniciAdi, account.sifre);
                }}
                style={{ backgroundColor: 'rgba(255,255,255,0.1)', borderRadius: 10, paddingHorizontal: 12, paddingVertical: 7 }}
              >
                <Text variant="label" color="onDeep">
                  {account.etiket}
                </Text>
              </PressableScale>
            ))}
          </Animated.View>
        )}
        <View style={{ height: 24 }} />
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
