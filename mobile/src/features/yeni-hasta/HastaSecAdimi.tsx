import { useState } from 'react';
import { Alert, Pressable, View } from 'react-native';
import type { ApiClient } from '@/api/client';
import { ApiError } from '@/api/errors';
import { useHastalar } from '@/api/hooks';
import type { HastaDetayi } from '@/api/types';
import { matchesQuery } from '@/lib/turkishSearch';
import { useTheme } from '@/theme/ThemeProvider';
import { radius } from '@/theme/tokens';
import { Button, FormField, Text } from '@/ui';
import { validateKimlik, type KimlikForm } from './dogrulama';
import { KimlikAdimi } from './KimlikAdimi';
import { HastaBulFormu } from './HastaBulFormu';
import type { Rol } from '@/lib/roleTabs';

export type SeciliHasta = { id: number; ad: string };

const EMPTY: KimlikForm = { adSoyad: '', cinsiyet: null, dogumTarihi: null, tcKimlik: '' };
const MAX_SONUC = 20;

type Props = { client: ApiClient; onSelect: (hasta: SeciliHasta) => void; rol?: Rol; doktorAdi?: string };

export function HastaSecAdimi({ client, onSelect, rol, doktorAdi }: Props) {
  const { colors } = useTheme();
  const hastalar = useHastalar();
  const [query, setQuery] = useState('');
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState<KimlikForm>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof KimlikForm, string>>>({});
  const [saving, setSaving] = useState(false);
  const matches = (hastalar.data ?? []).filter((h) => !query.trim() || matchesQuery(h.ad, query)).slice(0, MAX_SONUC);

  if (rol === 'hemsire' && !creating) {
    return <View style={{ gap: 14 }}><HastaBulFormu client={client} onSelect={onSelect} />
      <Text variant="label" color="inkMuted">Bugün açtıklarım</Text>
      {matches.map((h) => <Pressable key={h.id} accessibilityRole="button" accessibilityLabel={`${h.ad} hastasını seç`} onPress={() => onSelect({ id: h.id, ad: h.ad })}><Text variant="body">{h.ad}</Text></Pressable>)}
      <Button title="+ Yeni hasta kaydet" variant="deep" onPress={() => { setForm(EMPTY); setCreating(true); }} />
    </View>;
  }

  async function create(yineDeEkle = false) {
    const found = validateKimlik(form, new Date());
    if (!form.dogumTarihi) found.dogumTarihi = 'Doğum tarihi gerekli.';
    if (!form.cinsiyet) found.cinsiyet = 'Cinsiyet seçin.';
    setErrors(found);
    if (Object.keys(found).length > 0 || saving) return;
    setSaving(true);
    try {
      const hasta = await client.post<{ id: number; ad: string; doktor?: string | null }>('/api/m/hastalar', {
        ad_soyad: form.adSoyad.trim(), dogum_tarihi: form.dogumTarihi, cinsiyet: form.cinsiyet, yine_de_ekle: yineDeEkle,
      });
      void hastalar.refetch();
      if (rol === 'doktor' && hasta.doktor && doktorAdi && hasta.doktor !== doktorAdi) {
        Alert.alert('Randevu başka doktorda', `Bu hasta Dr. ${hasta.doktor} randevusunda; rapor ona gidecek ve dosyayı siz göremeyeceksiniz.`);
        return;
      }
      onSelect({ id: hasta.id, ad: hasta.ad });
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        // Arşiv hastası yalnız adla eşleşebilir: seçmeden önce kayıtlı hastanın kendi bilgisini göster.
        const mevcut = error.hastaId != null ? await client.get<HastaDetayi>(`/api/m/hastalar/${error.hastaId}`).catch(() => null) : null;
        const ozet = mevcut ? [mevcut.ad, mevcut.cinsiyet, mevcut.yas != null ? `${mevcut.yas} yaş` : null].filter(Boolean).join(' · ') : null;
        Alert.alert('Bu hasta zaten kayıtlı olabilir', ozet ? `Kayıtlı hasta: ${ozet}\nAynı kişi mi?` : 'Aynı ad (ve doğum tarihi) ile bir hasta var.', [
          { text: 'Vazgeç', style: 'cancel' },
          ...(mevcut ? [{ text: 'Onu seç', onPress: () => onSelect({ id: mevcut.id, ad: mevcut.ad }) }] : []),
          { text: 'Yine de yeni ekle', onPress: () => { void create(true); } },
        ]);
      } else {
        Alert.alert('Hasta kaydedilemedi', error instanceof Error && error.message ? error.message : 'Sunucuya yazılamadı.');
      }
    } finally {
      setSaving(false);
    }
  }

  if (creating) {
    return (
      <View style={{ gap: 14 }}>
        <KimlikAdimi
          form={form}
          errors={errors}
          onChange={(patch) => setForm((f) => ({ ...f, ...patch }))}
          onNext={() => { void create(); }}
          nextTitle={saving ? 'Kaydediliyor…' : 'Hastayı kaydet ve devam et'}
        />
        <Text variant="label" color="inkMuted">Ad ve doğum tarihi yalnızca hasta kaydında tutulur.</Text>
        <Button title="Geri: hasta listesi" variant="ghost" disabled={saving} onPress={() => setCreating(false)} />
      </View>
    );
  }

  return (
    <View style={{ gap: 12 }}>
      <FormField label="Hasta ara" value={query} onChangeText={setQuery} placeholder="Ad soyad" />
      {hastalar.isLoading && <Text variant="bodySmall" color="inkMuted">Hastalar yükleniyor…</Text>}
      {matches.map((h) => (
        <Pressable
          key={h.id}
          accessibilityRole="button"
          accessibilityLabel={`${h.ad} hastasını seç`}
          onPress={() => onSelect({ id: h.id, ad: h.ad })}
          style={{ padding: 12, borderRadius: radius.input, borderWidth: 1, borderColor: colors.line }}
        >
          <Text variant="body" weight={600}>{h.ad}</Text>
          <Text variant="label" color="inkMuted">{[h.cinsiyet, h.yas != null ? `${h.yas} yaş` : null].filter(Boolean).join(' · ')}</Text>
        </Pressable>
      ))}
      {!hastalar.isLoading && matches.length === 0 && (
        <Text variant="bodySmall" color="inkMuted">Eşleşen hasta yok.</Text>
      )}
      <Button title="+ Yeni hasta kaydet" variant="deep" onPress={() => { setForm({ ...EMPTY, adSoyad: query.trim() }); setCreating(true); }} />
    </View>
  );
}
