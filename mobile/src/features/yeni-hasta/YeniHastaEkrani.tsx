import { router, useFocusEffect } from 'expo-router';
import { Trash2 } from 'lucide-react-native';
import { useCallback, useRef, useState } from 'react';
import { Alert, Pressable, View } from 'react-native';
import Animated, { FadeInDown } from 'react-native-reanimated';
import { useAuth } from '@/auth/AuthProvider';
import type { BekleyenSonuc, RaporSonucu, TurOnerisi } from '@/api/types';
import { maskTcKimlik } from '@/lib/tcKimlik';
import { prefs, type DraftPatient } from '@/storage/prefs';
import { useTheme } from '@/theme/ThemeProvider';
import { Button, Card, Chip, Screen, Stamp, Text } from '@/ui';
import { HastaSecAdimi, type SeciliHasta } from './HastaSecAdimi';
import { RaporAdimi } from './RaporAdimi';
import { TurAdimi } from './TurAdimi';
import { deleteDraft, saveDraft } from './taslak';
import type { CropFraction } from './maske';
import type { PageOcr } from './ocr';
import { readReport, restoreOcr } from './ocr';
import { newRequestId, turBasligi } from './rapor';

type Adim = 'hasta' | 'sayfalar' | 'tur' | 'bitti';

const BASLIK: Record<Adim, string> = {
  hasta: 'Adım 1/3 · Hasta seçin ya da yeni hasta kaydedin',
  sayfalar: 'Adım 2/3 · Rapor sayfaları',
  tur: 'Adım 3/3 · Tür ve onay',
  bitti: '',
};
const SIRA: Adim[] = ['hasta', 'sayfalar', 'tur'];

export function YeniHastaEkrani() {
  const { colors } = useTheme();
  const { user, client } = useAuth();
  const ownerId = user?.id ?? 0;
  const [adim, setAdim] = useState<Adim>('hasta');
  const [hasta, setHasta] = useState<SeciliHasta | null>(null);
  const [pages, setPages] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [drafts, setDrafts] = useState<DraftPatient[]>([]);
  const [ocr, setOcr] = useState<Record<string, PageOcr>>({});
  const [reading, setReading] = useState(false);
  const readingRef = useRef(false);
  const crops = useRef<Record<string, CropFraction | null>>({});
  const [oneri, setOneri] = useState<TurOnerisi | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [saved, setSaved] = useState<RaporSonucu | null>(null);
  const [pending, setPending] = useState<BekleyenSonuc | null>(null);
  const [draftSaved, setDraftSaved] = useState(false);
  // Devam edilen taslağın kimliği: rapor sunucuya gidince (ya da yeniden taslak yapılınca) silinir.
  const [fromDraft, setFromDraft] = useState<string | null>(null);
  // Tekrar korumasının anahtarı: rapor başına bir kez; yalnız yeni raporda ya da sayfalar değişince yenilenir.
  const [istekKimligi, setIstekKimligi] = useState(newRequestId);

  const texts = pages.map((uri) => ocr[uri]?.result?.metin ?? '');

  function editText(uri: string, metin: string) {
    setOcr((old) => (old[uri]?.result ? { ...old, [uri]: { ...old[uri], result: { ...old[uri].result!, metin } } } : old));
  }

  async function readPages(uris: string[]) {
    if (readingRef.current) return;
    readingRef.current = true;
    setReading(true);
    try {
      for (const uri of uris) {
        setOcr((old) => ({ ...old, [uri]: { status: 'loading' } }));
        try {
          const result = await readReport(
            client,
            uri,
            (progress) => setOcr((old) => ({ ...old, [uri]: { status: 'loading', progress } })),
            undefined,
            crops.current[uri],
          );
          setOcr((old) => ({ ...old, [uri]: { status: 'done', result } }));
        } catch (error) {
          setOcr((old) => ({ ...old, [uri]: { status: 'error', error: error instanceof Error ? error.message : 'Rapor okunamadı.' } }));
        }
      }
    } finally {
      readingRef.current = false;
      setReading(false);
    }
  }

  useFocusEffect(
    useCallback(() => {
      prefs.getDraftsFor(ownerId).then(setDrafts);
    }, [ownerId]),
  );

  async function suggestType() {
    if (suggesting) return;
    setSuggesting(true);
    try {
      setOneri(await client.post<TurOnerisi>('/api/m/rapor/tur-onerisi', { sayfalar: texts }));
      setAdim('tur');
    } catch (error) {
      Alert.alert('Tür belirlenemedi', error instanceof Error && error.message ? error.message : 'Sunucuya ulaşılamadı.');
    } finally {
      setSuggesting(false);
    }
  }

  async function saveLocalDraft() {
    if (!hasta) return;
    setSaving(true);
    try {
      // Taslak cihazda kalır; sunucudaki hastanın adıyla etiketlenir.
      await saveDraft({ adSoyad: hasta.ad, cinsiyet: null, dogumTarihi: null, tcKimlik: '' }, pages, ownerId, pages.map((uri) => ocr[uri]?.result ?? null), hasta.id);
      if (fromDraft) {
        await deleteDraft(fromDraft, ownerId); // aynı rapor iki taslak olmasın
        setFromDraft(null);
      }
      setDrafts(await prefs.getDraftsFor(ownerId));
      setSaved(null);
      setDraftSaved(true);
      setAdim('bitti');
    } catch {
      Alert.alert('Kaydedilemedi', 'Taslak cihaza yazılamadı. Lütfen tekrar deneyin.');
    } finally {
      setSaving(false);
    }
  }

  /** Taslağın sayfalarını ve okunmuş metinlerini geri yükler; hasta biliniyorsa sayfalar adımından devam eder. */
  function resumeDraft(draft: DraftPatient) {
    crops.current = {};
    setPages(draft.sayfalar);
    setOcr(restoreOcr(draft.sayfalar, draft.ocr));
    setOneri(null);
    setSaved(null);
    setPending(null);
    setDraftSaved(false);
    setIstekKimligi(newRequestId());
    setFromDraft(draft.id);
    if (draft.hastaId) {
      setHasta({ id: draft.hastaId, ad: draft.adSoyad });
      setAdim('sayfalar');
    } else {
      setHasta(null); // eski taslakta hasta kimliği yok: hastayı yeniden seçtirir, sayfalar korunur
      setAdim('hasta');
    }
  }

  async function finishDraft() {
    if (!fromDraft) return;
    const id = fromDraft;
    setFromDraft(null);
    try {
      await deleteDraft(id, ownerId);
      setDrafts(await prefs.getDraftsFor(ownerId));
    } catch { /* taslak silinemese de rapor gönderildi; liste sonraki açılışta yenilenir */ }
  }

  function reset() {
    setFromDraft(null);
    setHasta(null);
    setPages([]);
    setOcr({});
    setOneri(null);
    setSaved(null);
    setPending(null);
    setDraftSaved(false);
    crops.current = {};
    setIstekKimligi(newRequestId());
    setAdim('hasta');
  }

  const altBaslik =
    adim === 'bitti' ? (saved ? 'Rapor sunucuya kaydedildi' : pending ? 'Doktor onayı bekleniyor' : 'Taslak kaydedildi') : `${BASLIK[adim]}${hasta && adim !== 'hasta' ? ` · ${hasta.ad}` : ''}`;

  return (
    <Screen>
      <View style={{ gap: 4 }}>
        <Text variant="title">Yeni rapor</Text>
        <Text variant="bodySmall" color="inkMuted">{altBaslik}</Text>
      </View>

      {adim !== 'bitti' && (
        <View style={{ flexDirection: 'row', gap: 6 }}>
          {SIRA.map((s, i) => (
            <View
              key={s}
              style={{ flex: 1, height: 4, borderRadius: 2, backgroundColor: i <= SIRA.indexOf(adim) ? colors.primary : colors.line }}
            />
          ))}
        </View>
      )}

      {adim === 'hasta' && (
        <Animated.View entering={FadeInDown.duration(350)}>
          <HastaSecAdimi client={client} rol={user?.rol} doktorAdi={user?.ad_soyad} onSelect={(h) => { setHasta(h); setAdim('sayfalar'); }} />
        </Animated.View>
      )}
      {adim === 'sayfalar' && (
        <Animated.View entering={FadeInDown.duration(350)}>
          <RaporAdimi
            pages={pages}
            onChange={(next) => { setPages(next); setIstekKimligi(newRequestId()); }}
            onBack={() => setAdim('hasta')}
            onSave={saveLocalDraft}
            saving={saving}
            ocr={ocr}
            reading={reading}
            onRead={readPages}
            onCrop={(uri, crop) => { crops.current[uri] = crop; }}
            onEditText={editText}
            onNext={() => { void suggestType(); }}
            nextLoading={suggesting}
          />
        </Animated.View>
      )}
      {adim === 'tur' && hasta && oneri && (
        <Animated.View entering={FadeInDown.duration(350)}>
          <TurAdimi
            client={client}
            hastaId={hasta.id}
            hastaAd={hasta.ad}
            oneri={oneri}
            sayfalar={texts}
            istekKimligi={istekKimligi}
            onOpenFile={() => router.push(`/dosya/${hasta.id}`)}
            onEditText={(index, metin) => editText(pages[index], metin)}
            onSaved={(result) => { setSaved(result); setAdim('bitti'); void finishDraft(); }}
            onPending={(result) => { setPending(result); setSaved(null); setDraftSaved(false); setAdim('bitti'); void finishDraft(); }}
            onBack={() => setAdim('sayfalar')}
          />
        </Animated.View>
      )}
      {adim === 'bitti' && saved && hasta && (
        <View style={{ gap: 18, paddingVertical: 20 }}>
          <Stamp title={turBasligi(saved.form_kodu, saved.form_adi)} subtitle="RAPOR KAYDEDİLDİ" />
          <Text variant="bodySmall" color="inkMuted" style={{ textAlign: 'center' }}>
            {`Rapor kaydedildi: ${saved.form_adi ?? saved.form_kodu}`}
          </Text>
          {Object.entries(saved.tablolar)
            .filter(([, n]) => n > 0)
            .map(([tablo, n]) => (
              <Text key={tablo} variant="mono" color="inkMuted" style={{ textAlign: 'center' }}>{`${tablo}: ${n} satır`}</Text>
            ))}
          {(saved.ilaclar.length > 0 || saved.semptom_sayisi > 0) && (
            <Text variant="bodySmall" color="inkMuted" style={{ textAlign: 'center' }}>
              {`${saved.semptom_sayisi} semptom ifadesi${saved.ilaclar.length ? `, ilaçlar: ${saved.ilaclar.join(', ')}` : ''}`}
            </Text>
          )}
          <Button title="Hastanın dosyasını aç" onPress={() => router.push(`/dosya/${hasta.id}`)} />
          <Button title="Yeni rapor başlat" variant="ghost" onPress={reset} />
        </View>
      )}
      {adim === 'bitti' && !saved && draftSaved && (
        <View style={{ gap: 18, paddingVertical: 20 }}>
          <Stamp title="TASLAK KAYDEDİLDİ" subtitle="RAPOR SAYFALARI VE OCR SONUÇLARI" />
          <Text variant="bodySmall" color="inkMuted" style={{ textAlign: 'center' }}>
            Fotoğraflar ve okunabilen metinler bu cihazda saklandı. Rapor henüz sunucuya eklenmedi.
          </Text>
          <Button title="Yeni rapor başlat" onPress={reset} />
        </View>
      )}
      {adim === 'bitti' && pending && (
        <View style={{ gap: 18, paddingVertical: 20 }}>
          <Stamp title="RAPOR GÖNDERİLDİ" subtitle="DOKTOR ONAYI BEKLENİYOR" />
          <Text variant="bodySmall" color="inkMuted" style={{ textAlign: 'center' }}>
            {pending.doktor ? `Rapor Dr. ${pending.doktor}'un onayına gönderildi.` : 'Rapor gönderildi; doktor atanınca iletilecek.'}
          </Text>
          <Button title="Yeni rapor başlat" variant="ghost" onPress={reset} />
        </View>
      )}

      {drafts.length > 0 && (
        <View style={{ gap: 8, marginTop: 10 }}>
          <Text variant="label" color="inkMuted">
            Cihazdaki taslaklar · {drafts.length}
          </Text>
          {drafts.map((draft) => (
            <Card key={draft.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text variant="body" weight={700}>
                  {draft.adSoyad}
                </Text>
                <Text variant="label" weight={500} color="inkMuted">
                  {[draft.cinsiyet, draft.tcKimlik ? maskTcKimlik(draft.tcKimlik) : null, `${draft.sayfalar.length} sayfa`]
                    .filter(Boolean)
                    .join(' · ')}
                </Text>
              </View>
              <Chip label="Taslak" tone="danger" />
              <Pressable accessibilityLabel={`${draft.adSoyad} taslağına devam et`} hitSlop={8} onPress={() => resumeDraft(draft)}>
                <Text variant="label" weight={700} color="primary">Devam et</Text>
              </Pressable>
              {draft.ocr?.some((item) => item?.metin) && (
                <Pressable accessibilityLabel="Okunan raporu göster" onPress={() => Alert.alert('Rapor metni', draft.ocr?.map((item, i) => `Sayfa ${i + 1}\n${item?.metin || 'Metin okunamadı.'}`).join('\n\n'))}>
                  <Text variant="label" color="primary">Metni gör</Text>
                </Pressable>
              )}
              <Pressable
                accessibilityLabel="Taslağı sil"
                hitSlop={8}
                onPress={async () => {
                  await deleteDraft(draft.id, ownerId);
                  setDrafts(await prefs.getDraftsFor(ownerId));
                }}
              >
                <Trash2 size={18} color={colors.inkMuted} />
              </Pressable>
            </Card>
          ))}
        </View>
      )}
    </Screen>
  );
}
