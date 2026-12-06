import type { GoogleSonuc } from '@/auth/google';

export type Ton = 'hata' | 'bilgi' | 'basari';
export type SonucMesaji = { baslik: string; metin: string; ton: Ton };

const MESAJLAR: Record<GoogleSonuc, SonucMesaji> = {
  tamam: { baslik: 'Giriş yapıldı', metin: 'Google hesabınızla giriş yapıldı.', ton: 'basari' },
  kayit_alindi: {
    baslik: 'Başvurunuz alındı',
    metin: 'Yönetici hesabınızı onayladıktan sonra Google ile giriş yapabilirsiniz.',
    ton: 'basari',
  },
  zaten_kayitli: {
    baslik: 'Zaten kayıtlısınız',
    metin: 'Bu Google hesabı zaten kayıtlı. Giriş ekranından Google ile giriş yapın.',
    ton: 'bilgi',
  },
  bekliyor: {
    baslik: 'Onay bekleniyor',
    metin: 'Hesabınız yönetici onayını bekliyor. Onaylanınca Google ile giriş yapabilirsiniz.',
    ton: 'bilgi',
  },
  reddedildi: {
    baslik: 'Başvuru reddedildi',
    metin: 'Bu hesap için başvurunuz reddedildi. Gerekirse yöneticiyle görüşün.',
    ton: 'hata',
  },
  kapali: {
    baslik: 'Hesap kapalı',
    metin: 'Bu hesap yönetici tarafından kapatılmış. Gerekirse yöneticiyle görüşün.',
    ton: 'hata',
  },
  kayitli_degil: {
    baslik: 'Kayıt bulunamadı',
    metin: 'Bu Google hesabıyla kayıtlı bir kullanıcı yok. Önce kayıt olun.',
    ton: 'bilgi',
  },
  alan_izinsiz: {
    baslik: 'Yalnızca Gmail hesapları',
    metin: 'Yalnızca doğrulanmış gmail.com hesaplarıyla giriş yapılabilir.',
    ton: 'hata',
  },
  baglandi: {
    baslik: 'Google hesabı bağlandı',
    metin: 'Artık bu hesaba Google ile de girebilirsiniz.',
    ton: 'basari',
  },
  baglanacak: { baslik: 'Bağlama tamamlanamadı', metin: 'Google hesabı bağlanamadı. Tekrar deneyin.', ton: 'hata' },
  baska_hesapta: {
    baslik: 'Hesap başka kullanıcıya bağlı',
    metin: 'Bu Google hesabı başka bir kullanıcıya bağlı. Farklı bir Google hesabı seçin.',
    ton: 'hata',
  },
  iptal: { baslik: 'İptal edildi', metin: 'Google işlemi tamamlanmadı.', ton: 'bilgi' },
  hata: {
    baslik: 'İşlem yapılamadı',
    metin: 'Google ile işlem sırasında bir sorun oluştu. Biraz sonra tekrar deneyin.',
    ton: 'hata',
  },
};

export function sonucMesaji(sonuc: GoogleSonuc): SonucMesaji {
  return MESAJLAR[sonuc];
}
