import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { createApiClient, type ApiClient } from '@/api/client';
import { ApiError } from '@/api/errors';
import { useServerUrl } from '@/api/ServerUrlProvider';
import type { GirisYaniti, Kullanici } from '@/api/types';
import { sameServer } from '@/lib/serverOrigin';
import { redeemGoogleLink, redeemGoogleLogin, runGoogleFlow, type GoogleSonuc } from './google';
import { tokenStore } from './tokenStore';

type Status = 'yukleniyor' | 'girissiz' | 'girisli' | 'baglanti_hatasi';
type Value = {
  status: Status;
  user: Kullanici | null;
  client: ApiClient;
  login: (kullaniciAdi: string, sifre: string) => Promise<void>;
  loginWithGoogle: () => Promise<GoogleSonuc>;
  registerWithGoogle: (adSoyad: string, rol: 'doktor' | 'hemsire') => Promise<GoogleSonuc>;
  linkGoogle: () => Promise<GoogleSonuc>;
  refreshUser: () => Promise<void>;
  changePassword: (eskiSifre: string, yeniSifre: string) => Promise<void>;
  logout: () => Promise<void>;
  retry: () => void;
};

const AuthContext = createContext<Value | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const { url, ready } = useServerUrl();
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Status>('yukleniyor');
  const [user, setUser] = useState<Kullanici | null>(null);
  const [attempt, setAttempt] = useState(0);
  const tokenRef = useRef<string | null>(null);
  const tokenServerRef = useRef<string | null>(null);
  const urlRef = useRef(url);
  urlRef.current = url;

  const logout = useCallback(async () => {
    if (tokenRef.current) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 3000);
      try {
        await fetch(`${urlRef.current.replace(/\/$/, '')}/api/m/cikis`, {
          method: 'POST', headers: { Authorization: `Bearer ${tokenRef.current}`, 'Content-Type': 'application/json' }, body: '{}', signal: controller.signal,
        });
      } catch { /* Ağ yokken de yerel oturum silinmeli. */ }
      finally { clearTimeout(timer); }
    }
    tokenRef.current = null;
    tokenServerRef.current = null;
    await tokenStore.clear();
    queryClient.clear();
    setUser(null);
    setStatus('girissiz');
  }, [queryClient]);

  const client = useMemo(
    () =>
      createApiClient({
        getBaseUrl: () => urlRef.current,
        // Token yalnızca kendisini veren sunucuya gönderilir; adres değişirse hiç eklenmez.
        getToken: () =>
          tokenRef.current && tokenServerRef.current && sameServer(tokenServerRef.current, urlRef.current) ? tokenRef.current : null,
        onUnauthorized: () => {
          void logout();
        },
      }),
    [logout],
  );

  useEffect(() => {
    if (!ready) return;
    let cancelled = false;
    (async () => {
      setStatus('yukleniyor');
      const stored = await tokenStore.get().catch(() => null);
      if (!stored || !sameServer(stored.server, urlRef.current)) {
        if (stored) await tokenStore.clear().catch(() => {});
        if (!cancelled) setStatus('girissiz');
        return;
      }
      tokenRef.current = stored.token;
      tokenServerRef.current = stored.server;
      try {
        const me = await client.get<Kullanici>('/api/m/ben');
        if (!cancelled) {
          setUser(me);
          setStatus('girisli');
        }
      } catch (error) {
        if (cancelled) return;
        if (error instanceof ApiError && error.kind === 'yetkisiz') return; // logout zaten çağrıldı
        setStatus('baglanti_hatasi');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [ready, client, attempt]);

  // Sunucu adresi oturum açıldıktan sonra değişirse eski sunucunun oturumu kapatılır.
  useEffect(() => {
    if (status === 'girisli' && tokenServerRef.current && !sameServer(tokenServerRef.current, url)) {
      void logout();
    }
  }, [url, status, logout]);

  const login = useCallback(
    async (kullaniciAdi: string, sifre: string) => {
      const result = await client.post<GirisYaniti>('/api/m/giris', { kullanici_adi: kullaniciAdi, sifre });
      tokenRef.current = result.token;
      tokenServerRef.current = urlRef.current;
      await tokenStore.set(result.token, urlRef.current);
      setUser(result.kullanici);
      setStatus('girisli');
    },
    [client],
  );

  const startSession = useCallback(async (result: { token: string; kullanici: Kullanici }) => {
    tokenRef.current = result.token;
    tokenServerRef.current = urlRef.current;
    await tokenStore.set(result.token, urlRef.current);
    setUser(result.kullanici);
    setStatus('girisli');
  }, []);

  const loginWithGoogle = useCallback(async (): Promise<GoogleSonuc> => {
    const flow = await runGoogleFlow(client, 'giris');
    if (flow.sonuc !== 'tamam' || !flow.kod || !flow.istemciGizli) return flow.sonuc;
    await startSession(await redeemGoogleLogin(client, flow.kod, flow.istemciGizli));
    return 'tamam';
  }, [client, startSession]);

  const registerWithGoogle = useCallback(
    async (adSoyad: string, rol: 'doktor' | 'hemsire'): Promise<GoogleSonuc> =>
      (await runGoogleFlow(client, 'kayit', { ad_soyad: adSoyad, rol_talebi: rol })).sonuc,
    [client],
  );

  const linkGoogle = useCallback(async (): Promise<GoogleSonuc> => {
    const flow = await runGoogleFlow(client, 'bagla');
    if (flow.sonuc !== 'baglanacak' || !flow.kod || !flow.istemciGizli) return flow.sonuc;
    setUser(await redeemGoogleLink(client, flow.kod, flow.istemciGizli));
    return 'baglandi';
  }, [client]);

  const refreshUser = useCallback(async () => {
    setUser(await client.get<Kullanici>('/api/m/ben'));
  }, [client]);

  /** Şifre değişince sunucu eski token'ları düşürür; dönen yeni token ile oturum sürer. */
  const changePassword = useCallback(
    async (eskiSifre: string, yeniSifre: string) => {
      await startSession(await client.post<GirisYaniti>('/api/m/sifre-degistir', { eski_sifre: eskiSifre, yeni_sifre: yeniSifre }));
    },
    [client, startSession],
  );

  const value = useMemo<Value>(
    () => ({ status, user, client, login, loginWithGoogle, registerWithGoogle, linkGoogle, refreshUser, changePassword, logout, retry: () => setAttempt((n) => n + 1) }),
    [status, user, client, login, loginWithGoogle, registerWithGoogle, linkGoogle, refreshUser, changePassword, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): Value {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth AuthProvider içinde kullanılmalı');
  return value;
}
