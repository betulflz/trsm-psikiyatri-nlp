import { useState } from 'react';
import { Alert, Pressable, TextInput, View } from 'react-native';
import type { ApiClient } from '@/api/client';
import { ApiError } from '@/api/errors';
import type { BekleyenSonuc, RaporKayitSonucu, RaporSonucu, TurOnerisi } from '@/api/types';
import { useTheme } from '@/theme/ThemeProvider';
import { fontFamily, radius } from '@/theme/tokens';
import { Button, Text } from '@/ui';
import { DateField } from './DateField';
import { buildReportBody, formAdi, FORM_TURLERI, KAYNAK_ACIKLAMASI, turBasligi } from './rapor';

type Props = {
  client: ApiClient;
  hastaId: number;
  hastaAd: string;
  oneri: TurOnerisi;
  sayfalar: string[];
  // Rapor başına bir kez üretilir (YeniHastaEkrani); adım yeniden açılınca değişmez.
  istekKimligi: string;
  onEditText: (index: number, metin: string) => void;
  onSaved: (result: RaporSonucu) => void;
  onPending?: (result: BekleyenSonuc) => void;
  onOpenFile: () => void;
  onBack: () => void;
};

function todayIso() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

export function TurAdimi({ client, hastaId, hastaAd, oneri, sayfalar, istekKimligi, onEditText, onSaved, onPending, onOpenFile, onBack }: Props) {
  const { colors } = useTheme();
  const [formKodu, setFormKodu] = useState(oneri.form_kodu);
  const [choosing, setChoosing] = useState(false);
  const [raporTarihi, setRaporTarihi] = useState(todayIso());
  const [consent, setConsent] = useState(false);
  const [saving, setSaving] = useState(false);
  const baslik = turBasligi(formKodu, formAdi(formKodu));

  async function save() {
    if (!consent || saving) return;
    setSaving(true);
    try {
      const result = await client.post<RaporKayitSonucu>('/api/m/raporlar', buildReportBody({
        hastaId, formKodu, onerilen: oneri.form_kodu, raporTarihi, sayfalar, istekKimligi,
      }));
      if ('durum' in result && result.durum === 'bekliyor') {
        Alert.alert('Rapor gönderildi', result.doktor ? `Rapor Dr. ${result.doktor}'un onayına gönderildi.` : 'Rapor gönderildi; doktor atanınca iletilecek.');
        onPending?.(result);
        return;
      }
      if (!('belge_id' in result)) return;
      if (result.tekrar) {
        Alert.alert('Rapor daha önce kaydedilmiş', 'Bu rapor daha önce kaydedilmiş; sunucudaki ilk sürüm korundu, son düzenlemeler gönderilmedi. Hastanın dosyasından kontrol edin.');
      }
      onSaved(result);
    } catch (error) {
      if (error instanceof ApiError && error.kod === 'istek_cakismasi') {
        Alert.alert('Rapor zaten kaydedilmiş olabilir', 'Bu rapor başka bir tür ya da hastayla zaten kaydedilmiş olabilir. İkinci kez kaydedilmedi; hastanın dosyasını açıp kontrol edin.', [
          { text: 'Kapat', style: 'cancel' },
          { text: 'Hastanın dosyasını aç', onPress: onOpenFile },
        ]);
        return;
      }
      Alert.alert('Kaydedilemedi', error instanceof Error && error.message ? error.message : 'Rapor sunucuya yazılamadı.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <View style={{ gap: 14 }}>
      <View style={{ gap: 4, padding: 12, borderRadius: radius.input, borderWidth: 1, borderColor: colors.primary }}>
        <Text variant="body" weight={700}>{baslik}</Text>
        <Text variant="label" color="inkMuted">
          {formKodu === oneri.form_kodu ? KAYNAK_ACIKLAMASI[oneri.kaynak] : 'tür doktor tarafından seçildi'}
        </Text>
        <Text variant="label" color="inkMuted">{`${hastaAd} · ${sayfalar.length} sayfa`}</Text>
      </View>

      <Button title="Türü değiştir" variant="ghost" onPress={() => setChoosing((c) => !c)} disabled={saving} />
      {choosing && (
        <View style={{ gap: 6 }}>
          {FORM_TURLERI.map((tur) => (
            <Pressable
              key={tur.kod}
              accessibilityRole="button"
              accessibilityLabel={`Tür: ${turBasligi(tur.kod, tur.ad)}`}
              accessibilityState={{ selected: tur.kod === formKodu }}
              onPress={() => { setFormKodu(tur.kod); setChoosing(false); setConsent(false); }}
              style={{ padding: 10, borderRadius: radius.input, borderWidth: 1, borderColor: tur.kod === formKodu ? colors.primary : colors.line }}
            >
              <Text variant="bodySmall">{turBasligi(tur.kod, tur.ad)}</Text>
            </Pressable>
          ))}
        </View>
      )}

      {sayfalar.map((metin, index) => (
        <View key={index} style={{ gap: 6 }}>
          <Text variant="label">{`Sayfa ${index + 1}`}</Text>
          <TextInput
            accessibilityLabel={`Sayfa ${index + 1} son metin`}
            multiline
            value={metin}
            editable={!saving}
            onChangeText={(text) => { setConsent(false); onEditText(index, text); }}
            style={{
              minHeight: 100, textAlignVertical: 'top', backgroundColor: colors.surface, borderRadius: radius.input,
              borderWidth: 1, borderColor: colors.line, padding: 12, fontFamily: fontFamily.mono, fontSize: 13, color: colors.ink,
            }}
          />
        </View>
      ))}

      <DateField label="Rapor tarihi" value={raporTarihi} onChange={setRaporTarihi} />

      <Pressable
        accessibilityRole="checkbox"
        accessibilityLabel="Metni ve türü kontrol ettim; kimlik bilgisi kalmadı"
        accessibilityState={{ checked: consent }}
        onPress={() => setConsent((c) => !c)}
        style={{ flexDirection: 'row', gap: 10, alignItems: 'flex-start' }}
      >
        <View style={{ width: 22, height: 22, borderRadius: 6, borderWidth: 2, borderColor: colors.primary, backgroundColor: consent ? colors.primary : 'transparent' }} />
        <Text variant="bodySmall" style={{ flex: 1 }}>
          Metni ve türü kontrol ettim; metinde ad, TC, adres, telefon veya dosya numarası kalmadı.
        </Text>
      </Pressable>
      <Button title="Raporu kaydet" onPress={save} loading={saving} disabled={!consent || saving} />
      <Text variant="label" color="inkMuted">Hastanın adı yalnızca hasta kaydında durur; rapor metninden sunucuda yeniden temizlenir.</Text>
      <Button title="Geri: sayfalar" variant="ghost" disabled={saving} onPress={onBack} />
    </View>
  );
}
