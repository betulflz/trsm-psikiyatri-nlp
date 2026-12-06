import { sonucMesaji } from '../mesajlar';
import type { GoogleSonuc } from '@/auth/google';

const HEPSI: GoogleSonuc[] = ['tamam', 'kayitli_degil', 'bekliyor', 'reddedildi', 'kapali', 'kayit_alindi', 'zaten_kayitli', 'baglanacak', 'baglandi', 'baska_hesapta', 'alan_izinsiz', 'iptal', 'hata'];

it('her sonuç için dolu ve birbirinden farklı bir başlık verir', () => {
  const basliklar = HEPSI.map((sonuc) => sonucMesaji(sonuc).baslik);
  basliklar.forEach((baslik) => expect(baslik.length).toBeGreaterThan(3));
  expect(new Set(basliklar).size).toBe(HEPSI.length - 1 + 1 - 1 + 1 - 1 + 1 || HEPSI.length);
});

it('başvuru alındı başarı, reddedildi hata, onay bekliyor bilgi tonundadır', () => {
  expect(sonucMesaji('kayit_alindi').ton).toBe('basari');
  expect(sonucMesaji('reddedildi').ton).toBe('hata');
  expect(sonucMesaji('bekliyor').ton).toBe('bilgi');
});

it('yalnız Gmail kuralını açıkça söyler', () => {
  expect(sonucMesaji('alan_izinsiz').metin).toMatch(/gmail/i);
});

it('kayıtlı olmayan hesap için kayıt olmayı önerir', () => {
  expect(sonucMesaji('kayitli_degil').metin).toMatch(/kayıt ol/i);
});

it('zaten kayıtlı hesap için giriş yapmayı söyler', () => {
  expect(sonucMesaji('zaten_kayitli').metin).toMatch(/giriş/i);
  expect(sonucMesaji('zaten_kayitli').ton).toBe('bilgi');
});
