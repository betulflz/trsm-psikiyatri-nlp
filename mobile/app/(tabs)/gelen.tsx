import { router } from 'expo-router';
import { Screen } from '@/ui';
import { GelenKutusuEkrani } from '@/features/gelen-kutusu/GelenKutusuEkrani';
export default function GelenRoute() { return <Screen><GelenKutusuEkrani onOpen={(id) => router.push(`/bekleyen/${id}`)} /></Screen>; }
