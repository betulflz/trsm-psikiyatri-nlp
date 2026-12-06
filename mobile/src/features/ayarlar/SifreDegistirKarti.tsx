import { useState } from 'react';
import { describeError } from '@/api/errors';
import { useAuth } from '@/auth/AuthProvider';
import { useTheme } from '@/theme/ThemeProvider';
import { Button, Card, FormField, Text } from '@/ui';

export const MIN_SIFRE = 8;

/** Girilen alanlardan kullanıcıya gösterilecek ilk sorunu döndürür; sorun yoksa null. */
export function sifreSorunu(eski: string, yeni: string, tekrar: string): string | null {
  if (!eski) return 'Mevcut şifrenizi girin.';
  if (yeni.length < MIN_SIFRE) return `Yeni şifre en az ${MIN_SIFRE} karakter olmalı.`;
  if (yeni === eski) return 'Yeni şifre eskisinden farklı olmalı.';
  if (yeni !== tekrar) return 'Yeni şifreler aynı değil.';
  return null;
}

export function SifreDegistirKarti() {
  const { colors } = useTheme();
  const { changePassword } = useAuth();
  const [acik, setAcik] = useState(false);
  const [eski, setEski] = useState('');
  const [yeni, setYeni] = useState('');
  const [tekrar, setTekrar] = useState('');
  const [hata, setHata] = useState<string | null>(null);
  const [basari, setBasari] = useState(false);
  const [calisiyor, setCalisiyor] = useState(false);

  async function kaydet() {
    setBasari(false);
    const sorun = sifreSorunu(eski, yeni, tekrar);
    if (sorun) {
      setHata(sorun);
      return;
    }
    setHata(null);
    setCalisiyor(true);
    try {
      await changePassword(eski, yeni);
      setEski('');
      setYeni('');
      setTekrar('');
      setAcik(false);
      setBasari(true);
    } catch (error) {
      setHata(describeError(error).message);
    } finally {
      setCalisiyor(false);
    }
  }

  return (
    <Card style={{ gap: 10 }}>
      <Text variant="body" weight={700}>
        Şifre
      </Text>
      {basari && (
        <Text variant="bodySmall" color="primary">
          Şifreniz değiştirildi. Diğer cihazlardaki oturumlarınız kapandı.
        </Text>
      )}
      {!acik ? (
        <Button title="Şifreyi değiştir" variant="ghost" onPress={() => setAcik(true)} />
      ) : (
        <>
          <FormField label="Mevcut şifre" value={eski} onChangeText={setEski} secureTextEntry autoCapitalize="none" textContentType="password" />
          <FormField label="Yeni şifre" value={yeni} onChangeText={setYeni} secureTextEntry autoCapitalize="none" textContentType="newPassword" />
          <FormField
            label="Yeni şifre (tekrar)"
            value={tekrar}
            onChangeText={setTekrar}
            secureTextEntry
            autoCapitalize="none"
            textContentType="newPassword"
            onSubmitEditing={() => void kaydet()}
          />
          {hata && (
            <Text variant="bodySmall" style={{ color: colors.danger }}>
              {hata}
            </Text>
          )}
          <Button title="Şifreyi kaydet" onPress={() => void kaydet()} loading={calisiyor} />
          <Button
            title="Vazgeç"
            variant="ghost"
            onPress={() => {
              setAcik(false);
              setHata(null);
              setEski('');
              setYeni('');
              setTekrar('');
            }}
            disabled={calisiyor}
          />
        </>
      )}
    </Card>
  );
}
