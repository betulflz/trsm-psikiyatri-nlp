import { router } from 'expo-router';
import { GelenKutusuEkrani } from '@/features/gelen-kutusu/GelenKutusuEkrani';
export default function GelenRoute() { return <GelenKutusuEkrani onOpen={(id) => router.push(`/bekleyen/${id}`)} />; }
