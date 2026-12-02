import { Redirect } from 'expo-router';

/** Google'dan dönüş bağlantısı (psikord://google, exp://…/--/google) yönlendiriciye ulaşırsa bilinmeyen rota hatası göstermesin. */
export default function GoogleDonus() {
  return <Redirect href="/" />;
}
