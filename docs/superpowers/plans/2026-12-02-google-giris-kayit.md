# Google ile giriş/kayıt (yönetici onaylı) ve arayüz tamamlama — Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mobil uygulamada yalnız `gmail.com` hesaplarıyla Google girişi ve kaydı; kayıt olan kişi yönetici onayına kadar hiçbir veriye erişemez; arayüz eksiklerinin listelenmesi ve Oracle'a planlı taşıma hazırlığı.

**Architecture:** Tarayıcı tabanlı OAuth kodu akışı, kod değişimi ve kimlik doğrulaması sunucuda (Flask, `trsm/mobile_api/`). Telefon `expo-web-browser` ile Google'ı açar, sunucu tek kullanımlık kısa ömürlü `kod` ile uygulamaya döner, uygulama kodu mevcut oturum jetonuyla (`issue_token`) değiştirir. Hesap durumu (`aktif|bekliyor|reddedildi`) `kullanici` tablosunda tutulur ve her istekte `requires()` içinde denetlenir.

**Tech Stack:** Python 3.12/Flask/psycopg, `google-auth` (kimlik jetonu doğrulama, yeni bağımlılık), pytest (`tests.pg.fresh_database_url`); Expo SDK 58, React Native, `expo-web-browser` (yeni), TanStack Query, Jest.

**Spec:** `docs/superpowers/specs/2026-12-02-google-giris-kayit-design.md`

## Global Constraints

- Kayıt ve giriş yalnız doğrulanmış (`email_verified: true`) `gmail.com` hesaplarına açık; alan `TRSM_GOOGLE_IZINLI_ALAN` (varsayılan `gmail.com`).
- Ortam değişkenleri yalnız sunucuda: `TRSM_GOOGLE_CLIENT_ID`, `TRSM_GOOGLE_CLIENT_SECRET`, `TRSM_PUBLIC_URL`. Mobil pakete ve günlüğe girmez.
- Geri dönüş adresi şeması yalnız `psikord`, `exp`, `exps`.
- `state`: 10 dk, tek kullanımlık. `kod`: 60 sn, tek kullanımlık. PKCE (S256).
- `durum != 'aktif'` hesap: giriş yok, mevcut token geçersiz, doktor/hemşire listelerinde görünmez.
- Yalnız `admin` onaylar/reddeder; her karar `islem_kaydi`'na yazılır (hasta adı/metin yazılmaz).
- Arayüz metinleri Türkçe; hasta verisi okunmaz; testler yalnız uydurma veriyle (`tests/pg.py`).
- Gerçek Google'a ağ çağrısı testlerde yapılmaz; `GoogleClient` enjekte edilir.
- Kod `uv run pytest` (206+ test, şu an 580 geçiyor) ve mobilde `npm test`, `npx tsc --noEmit` temiz kalır.

## Review Focus

1. Aynı `state`'i iki kez kullanmak ya da süresi dolmuş `state`/`kod` → reddedilir, ikinci kullanım token vermez.
2. Aynı Google hesabı iki kez kayıt olur → ikinci kayıt yeni satır açmaz; reddedilmiş hesap kendiliğinden yeniden açılmaz.
3. Bekleyen/reddedilen hesabın (kayıt öncesi alınmış) token'ı ve şifresiz-Google hesabına `/giris` ile herhangi bir şifre → 401.
4. Bekleyen hesap `/doktorlar` listesinde ve atama/randevu eşleşmesinde görünmez.
5. `geri_donus` adresi izinsiz şema/sunucu (ör. `https://kotu.example`) → `baslat` 400; Google'da kullanıcı vazgeçerse uygulama anlamlı mesaj gösterir.

---

## File Structure

- Modify `trsm/schema.sql` — `kullanici` sütunları, `google_oturum` tablosu.
- Modify `trsm/db.py` — `SCHEMA_TABLES` listesine `google_oturum` (önce silinir).
- Modify `trsm/mobile_api/users.py` — durum/rol_talebi, Google kullanıcı işlevleri.
- Modify `trsm/mobile_api/audit.py` — yeni işlem adları.
- Create `trsm/mobile_api/google_oauth.py` — PKCE, yapılandırma, istemci, jeton iddia denetimi.
- Create `trsm/mobile_api/google_flow.py` — `google_oturum` durum makinesi (başlat/tamamla/bozdur).
- Modify `trsm/mobile_api/blueprint.py` — `_public`, `requires()`, yeni uç noktalar.
- Modify `demo_server.py` — `GoogleClient`'ı ortamdan kurup blueprint'e verir.
- Create `tests/test_google_oauth.py`, `tests/test_google_flow.py`, `tests/test_mobile_google_endpoints.py`, `tests/test_mobile_user_approval.py`; modify `tests/test_mobile_endpoints.py` (kullanıcı sözlüğü).
- Create `mobile/src/auth/google.ts`; modify `mobile/src/auth/AuthProvider.tsx`, `mobile/src/api/types.ts`, `mobile/src/api/hooks.ts`, `mobile/app/giris.tsx`; create `mobile/app/kayit.tsx`, `mobile/src/features/kayit/KayitEkrani.tsx`; modify `mobile/src/features/admin/KullanicilarEkrani.tsx`, `mobile/src/features/ayarlar/AyarlarEkrani.tsx`, `mobile/src/lib/roleTabs.ts` / `mobile/app/(tabs)/_layout.tsx` (rozet); tests under `mobile/src/**/__tests__/`.
- Create `docs/google_oauth_kurulum.md`, `docs/arayuz_eksik_listesi.md`, `docs/oracle_tasima_kontrol_listesi.md`.

---

### Task 1: Hesap durumu ve kullanıcı işlevleri

**Files:**
- Modify: `trsm/schema.sql` (273–274 civarındaki `ALTER TABLE kullanici` blokunun altına), `trsm/db.py` (`SCHEMA_TABLES`), `trsm/mobile_api/users.py`, `trsm/mobile_api/audit.py`
- Test: `tests/test_mobile_user_approval.py`, `tests/test_mobile_users.py`

**Interfaces:**
- Produces (`trsm/mobile_api/users.py`):
  - `_KEYS` sonuna `"durum"`, `"rol_talebi"` eklenir.
  - `authenticate(conn, kullanici_adi, sifre) -> dict | None` — `durum != 'aktif'` ise `None`.
  - `find_by_google_sub(conn, sub: str) -> dict | None`
  - `create_google_user(conn, email: str, sub: str, ad_soyad: str, rol_talebi: str) -> dict` — `durum='bekliyor'`, `rol=rol_talebi`, kullanılamaz rastgele `sifre_hash`, `kullanici_adi` e-postanın yerel kısmından (çakışırsa `-2`, `-3`…); commit eder.
  - `link_google(conn, user_id: int, sub: str, email: str) -> bool` — `sub` başka hesapta ise `False`.
  - `list_pending(conn) -> list[dict]` — `durum='bekliyor'`, en eski önce.
  - `decide(conn, user_id: int, admin_id: int, approve: bool, rol: str | None = None) -> dict | None` — yalnız `bekliyor` hesaba uygulanır (aksi `None`); onayda `rol` verilmişse `ROLLER` içinde olmalı, yoksa `rol_talebi`; `onaylayan_id`, `onay_zamani` yazılır; commit eder.
- `audit.ISLEMLER`'e eklenir: `"google_kayit"`, `"google_baglandi"`, `"kullanici_onayladi"`, `"kullanici_reddetti"`.

- [ ] **Step 1: Failing tests** in `tests/test_mobile_user_approval.py`: `test_create_google_user_is_pending_and_cannot_login` (create → `authenticate(conn, ad, "x")` is `None` for any password incl. `""`), `test_username_collision_gets_suffix` (`ali@gmail.com` iki farklı `sub` → `ali`, `ali-2`), `test_decide_approve_sets_role_and_actor` (`approve=True, rol="doktor"` → `durum='aktif'`, `onaylayan_id`, `onay_zamani` dolu; `authenticate` hâlâ `None` çünkü şifre yok; `find_by_google_sub` bulur), `test_decide_only_from_pending` (ikinci karar `None`; reddedilen onaylanamaz), `test_decide_rejects_unknown_role` (`rol="x"` → `ValueError`), `test_link_google_refuses_sub_used_elsewhere`, `test_existing_users_stay_active` (`ensure_user` hesabı `durum='aktif'`).
- [ ] **Step 2:** `uv run pytest tests/test_mobile_user_approval.py -v` → FAIL (işlevler yok).
- [ ] **Step 3:** `schema.sql`'e `durum TEXT NOT NULL DEFAULT 'aktif' CHECK (durum IN ('aktif','bekliyor','reddedildi'))`, `rol_talebi TEXT CHECK (rol_talebi IN ('doktor','hemsire'))`, `onaylayan_id INTEGER REFERENCES kullanici(id)`, `onay_zamani TEXT` için `ALTER TABLE kullanici ADD COLUMN IF NOT EXISTS …`; `users.py` işlevlerini yaz. Rastgele özet: `generate_password_hash(secrets.token_urlsafe(32))`.
- [ ] **Step 4:** Aynı testler + `tests/test_mobile_users.py` → PASS.
- [ ] **Step 5: Commit** `feat: kullanıcı hesap durumu ve Google kullanıcı işlevleri`.

---

### Task 2: Google OAuth istemcisi

**Files:**
- Create: `trsm/mobile_api/google_oauth.py`; Modify: `pyproject.toml` (`google-auth>=2.30`)
- Test: `tests/test_google_oauth.py`

**Interfaces:**
- Produces:
  - `class GoogleError(Exception)` — `.kod` ∈ {`jeton_gecersiz`, `eposta_dogrulanmamis`, `alan_izinsiz`, `degisim_basarisiz`}.
  - `make_pkce() -> tuple[str, str]` — `(verifier, S256 challenge)`; verifier 43–128 karakter.
  - `@dataclass GoogleConfig(client_id, client_secret, redirect_uri, allowed_domain)`; `GoogleConfig.from_env(env) -> GoogleConfig | None` (kimlik ya da sır yoksa `None`; `redirect_uri = TRSM_PUBLIC_URL.rstrip('/') + '/api/m/google/geri'`; `allowed_domain` varsayılan `"gmail.com"`).
  - `check_claims(claims: dict, client_id: str, allowed_domain: str | None, now: float) -> dict` — `{"sub","email","ad_soyad"}` döner. Denetler: `iss ∈ {accounts.google.com, https://accounts.google.com}`, `aud == client_id`, `exp > now`, `email_verified is True`, e-posta alanı `allowed_domain` (büyük/küçük harf duyarsız).
  - `class GoogleClient(config, *, http=None, verify=None)`: `authorization_url(state: str, code_challenge: str) -> str` (scope `openid email profile`, `prompt=select_account`, `code_challenge_method=S256`); `exchange(code: str, code_verifier: str) -> dict` (Google token uç noktasına POST, dönen `id_token`'ı `verify` — varsayılan `google.oauth2.id_token.verify_oauth2_token` — ile doğrular, `check_claims` uygular; ağ/ayrıştırma hatası `GoogleError("degisim_basarisiz")`).

- [ ] **Step 1: Failing tests:** `test_make_pkce_challenge_matches_verifier` (S256 base64url, dolgusuz), `test_authorization_url_contains_state_challenge_redirect_and_client`, `test_check_claims_accepts_valid_gmail`, parametrik `test_check_claims_rejects` (yanlış `aud`, süresi geçmiş, `email_verified False`, `@ornek.com` alanı, `iss` yanlış → ilgili `GoogleError.kod`), `test_exchange_uses_injected_http_and_verifier` (sahte `http` code+verifier+secret alır, sahte `verify` iddiaları döner), `test_exchange_wraps_network_error`, `test_config_from_env_missing_returns_none`.
- [ ] **Step 2:** FAIL doğrula. **Step 3:** Uygula (`urllib.request` ile POST; `verify(token, requests.Request(), client_id)` yerine enjekte edilebilir çağrı). **Step 4:** PASS. **Step 5: Commit** `feat: Google OAuth istemcisi (PKCE, iddia denetimi)`.

---

### Task 3: Google akış durumu (`google_oturum`)

**Files:**
- Modify: `trsm/schema.sql` (yeni tablo), `trsm/db.py` (`SCHEMA_TABLES` başına `"google_oturum"`)
- Create: `trsm/mobile_api/google_flow.py`
- Test: `tests/test_google_flow.py`

**Interfaces:**
- Consumes: Task 1 `users.*`, Task 2 `make_pkce`.
- Produces (`google_flow.py`):
  - `RETURN_SCHEMES = ("psikord", "exp", "exps")`; `valid_return_url(url: str) -> bool` (şema izinli, uzunluk ≤ 300, boşluk/satır sonu yok).
  - `start(conn, amac: str, geri_donus: str, *, ad_soyad=None, rol_talebi=None, kullanici_id=None, now=None) -> dict` → `{"state","verifier"}`. `amac ∈ {"giris","kayit","bagla"}`; `kayit` için `ad_soyad` (2–80 karakter) ve `rol_talebi ∈ {doktor, hemsire}` zorunlu; `bagla` için `kullanici_id` zorunlu; hatada `ValueError`. State 10 dk.
  - `complete(conn, state: str, identity: dict, *, now=None) -> dict` → `{"geri_donus", "sonuc", "kod"}`. `identity = {"sub","email","ad_soyad"}`. `sonuc`: `tamam` (aktif hesap; `kod` = 60 sn tek kullanımlık), `kayitli_degil`, `bekliyor`, `reddedildi`, `kayit_alindi` (yeni bekleyen hesap oluşturuldu, `google_kayit` işlemi yazılır), `baglandi` (`google_baglandi` yazılır), `baska_hesapta`. Bilinmeyen/süresi dolmuş/kullanılmış `state` → `ValueError`. `state` her halükârda tüketilir.
  - `fail(conn, state: str, sonuc: str, *, now=None) -> dict | None` → Google/değişim hatasında `{"geri_donus","sonuc"}` (`hata` ya da `iptal`).
  - `redeem(conn, kod: str, *, now=None) -> dict | None` → kullanıcı sözlüğü; `kod` tek kullanımlık, süresi 60 sn, kullanıcı hâlâ `aktif` olmalı.

- [ ] **Step 1: Failing tests:** her `sonuc` için bir test (aktif/yok/bekliyor/reddedilmiş/kayıt/bağla/başka hesapta); `test_state_is_single_use` (ikinci `complete` `ValueError`); `test_state_expires_after_ten_minutes`; `test_kod_single_use_and_expires_after_sixty_seconds`; `test_register_twice_with_same_sub_does_not_duplicate` (ikinci `kayit` sonucu `bekliyor`, `kullanici` satır sayısı 1); `test_rejected_user_stays_rejected_on_register` (`reddedildi`, durum değişmez); `test_start_validates_inputs` (kötü amaç, eksik ad, `rol_talebi="admin"`, `geri_donus="https://kotu.example"` → `ValueError`); `test_redeem_refuses_user_no_longer_active`.
- [ ] **Step 2:** FAIL. **Step 3:** Uygula; `state`/`kod` `secrets.token_urlsafe(32)`; kod veritabanında düz saklanır (60 sn ömürlü) ya da SHA-256 özeti (öneri: özet). **Step 4:** PASS. **Step 5: Commit** `feat: Google giriş akışı durum makinesi`.

---

### Task 4: Google uç noktaları ve oturum güvenliği

**Files:**
- Modify: `trsm/mobile_api/blueprint.py`, `demo_server.py`
- Test: `tests/test_mobile_google_endpoints.py`, `tests/test_mobile_endpoints.py` (giriş gövdesine `durum`, `google_eposta`)

**Interfaces:**
- Consumes: Task 1–3.
- Produces:
  - `create_mobile_blueprint(..., google_client=None)` — `google_client` verilmezse Google uç noktaları `503 {"kod":"google_kapali"}`.
  - `_public(user)` ek alanlar: `"durum"`, `"google_eposta"` (yalnız kendi hesabı ve admin listesi).
  - `requires()` `user["durum"] != "aktif"` ise `401 oturum_gecersiz`.
  - `POST /api/m/google/baslat` gövde `{amac, geri_donus, ad_soyad?, rol_talebi?}` → `{"url": <Google adresi>}`; `bagla` yalnız geçerli Bearer ile; hatalı gövde 400.
  - `GET /api/m/google/geri?code&state[&error]` → `302` ile `geri_donus + "?sonuc=…[&kod=…]"`; geçersiz/süresi dolmuş `state` → `400` sade metin (yönlendirme yok); Google `error=access_denied` → `fail(..., "iptal")`; `GoogleError` → `fail(..., "hata")`.
  - `POST /api/m/google/degistir` gövde `{"kod"}` → `/giris` ile aynı gövde `{"token","kullanici"}`; geçersiz kod 401 `kod_gecersiz`.
  - Denemeler `limiter` ile kaynak adresine göre sınırlanır (`google` anahtarı); `/giris` Google-only hesapta her şifre için 401 `hatali_giris`.
  - `demo_server.py`: `GoogleConfig.from_env(os.environ)` varsa `GoogleClient(config)` verilir.

- [ ] **Step 1: Failing tests** (sahte `GoogleClient`: `authorization_url` sabit adres döner, `exchange` ayarlanabilir kimlik ya da `GoogleError`): `test_full_register_flow_ends_pending_without_token`; `test_login_flow_active_user_redeems_token_once` (`geri` → `kod`; `degistir` token verir; ikinci `degistir` 401; token ile `/ben` 200); `test_login_unknown_google_redirects_kayitli_degil`; `test_state_replay_gets_400`; `test_geri_donus_with_foreign_scheme_rejected` (400); `test_user_cancel_redirects_iptal`; `test_pending_user_old_token_is_invalid` (kullanıcıyı `aktif` yapıp token al, sonra `durum='reddedildi'` → `/ben` 401); `test_google_only_account_cannot_use_password_login`; `test_link_flow_sets_google_bagli` (`/ben.google_bagli` True); `test_google_disabled_returns_503`; `test_rate_limit_after_repeated_bad_codes` (429).
- [ ] **Step 2:** FAIL. **Step 3:** Uygula; yönlendirme adresine sorgu eklerken mevcut sorgu dizgisini koru (`?`/`&`). **Step 4:** `uv run pytest tests/test_mobile_google_endpoints.py tests/test_mobile_endpoints.py -v` PASS. **Step 5: Commit** `feat: Google giriş/kayıt/bağlama uç noktaları`.

---

### Task 5: Yönetici onayı uç noktaları

**Files:**
- Modify: `trsm/mobile_api/blueprint.py` (`/kullanicilar`, `/doktorlar` ve atama/randevu eşleştirmesinin kullanıcı sorguları: `trsm/mobile_api/assignment.py`)
- Test: `tests/test_mobile_user_approval.py`

**Interfaces:**
- Consumes: Task 1 `list_pending`, `decide`.
- Produces:
  - `GET /api/m/kullanicilar` yanıtı `{"kullanicilar": [...], "bekleyen_sayisi": int}`; her kullanıcıda `durum`, `rol_talebi`, `google_eposta`, `olusturma_zamani`.
  - `POST /api/m/kullanicilar/<int:user_id>/onayla` gövde `{"rol": "doktor"|"hemsire"|"admin"}` → güncel kullanıcı; `reddet` gövdesiz → güncel kullanıcı. İkisi de yalnız `admin`; bekleyen olmayan hesapta 409 `durum_uygun_degil`; bilinmeyen rol 400. Her ikisi `kullanici_onayladi` / `kullanici_reddetti` yazar (`ayrinti={"kullanici_id": id, "rol": rol}`).
  - `GET /api/m/doktorlar`, randevu adı eşleştirme ve atanmamış-hasta kapsamı yalnız `durum='aktif'` doktorları kullanır.

- [ ] **Step 1: Failing tests:** `test_only_admin_can_decide` (doktor 403), `test_approve_makes_account_usable_for_google_login` (bekleyen hesap onayla → `degistir` akışıyla giriş), `test_reject_blocks_login`, `test_decide_non_pending_returns_409`, `test_pending_count_in_user_list`, `test_pending_doctor_absent_from_doctors_list` (`/doktorlar`), `test_decision_is_audited` (`islem_kaydi`).
- [ ] **Step 2:** FAIL. **Step 3:** Uygula. **Step 4:** Tam paket `uv run pytest -q` PASS. **Step 5: Commit** `feat: yönetici kullanıcı onayı ve ret uç noktaları`.

---

### Task 6: Mobil Google akışı (kütüphane katmanı)

**Files:**
- Create: `mobile/src/auth/google.ts`; Modify: `mobile/src/auth/AuthProvider.tsx`, `mobile/src/api/types.ts`, `mobile/package.json` (`expo-web-browser`, `npx expo install expo-web-browser`)
- Test: `mobile/src/auth/__tests__/google.test.ts`

**Interfaces:**
- Produces:
  - `type GoogleSonuc = 'tamam' | 'kayitli_degil' | 'bekliyor' | 'reddedildi' | 'kayit_alindi' | 'baglandi' | 'baska_hesapta' | 'iptal' | 'hata'`
  - `parseGoogleReturn(url: string): { sonuc: GoogleSonuc; kod?: string }` — bilinmeyen/eksik `sonuc` → `{sonuc: 'hata'}`.
  - `runGoogleFlow(client: ApiClient, amac: 'giris' | 'kayit' | 'bagla', ekstra?: { ad_soyad?: string; rol_talebi?: 'doktor' | 'hemsire' }, deps?: { openAuthSession?: typeof WebBrowser.openAuthSessionAsync; returnUrl?: string }): Promise<{ sonuc: GoogleSonuc; kod?: string }>` — `POST /api/m/google/baslat` (geri dönüş `Linking.createURL('google')`), tarayıcıyı açar, `dismiss/cancel` → `iptal`.
  - `Kullanici` tipine `durum: 'aktif' | 'bekliyor' | 'reddedildi'`, `google_eposta?: string | null`, `rol_talebi?: string | null`.
  - `AuthProvider` değere ekler: `loginWithGoogle(): Promise<GoogleSonuc>` (`tamam` ise `/api/m/google/degistir` ile token'ı kaydedip `girisli` yapar), `registerWithGoogle(adSoyad: string, rol: 'doktor' | 'hemsire'): Promise<GoogleSonuc>`, `refreshUser(): Promise<void>`.

- [ ] **Step 1: Failing tests:** `parseGoogleReturn` her `sonuc` için; bozuk URL → `hata`; `runGoogleFlow` sahte `openAuthSession` ile: başarı URL'si → `{sonuc:'tamam', kod:'abc'}`; `{type:'cancel'}` → `iptal`; `baslat` hatasında `ApiError` yukarı fırlatılır.
- [ ] **Step 2:** `cd mobile && npx jest src/auth` → FAIL. **Step 3:** Uygula. **Step 4:** PASS + `npx tsc --noEmit`. **Step 5: Commit** `feat(mobil): Google akış katmanı ve AuthProvider`.

---

### Task 7: Giriş ve kayıt ekranları

**Files:**
- Modify: `mobile/app/giris.tsx`; Create: `mobile/app/kayit.tsx`, `mobile/src/features/kayit/KayitEkrani.tsx`, `mobile/src/features/kayit/mesajlar.ts`
- Test: `mobile/src/features/kayit/__tests__/KayitEkrani.test.tsx`, `mobile/src/features/kayit/__tests__/mesajlar.test.ts`

**Interfaces:**
- Consumes: Task 6 `loginWithGoogle`, `registerWithGoogle`, `GoogleSonuc`.
- Produces: `sonucMesaji(sonuc: GoogleSonuc): { baslik: string; metin: string; ton: 'hata' | 'bilgi' | 'basari' }` (`mesajlar.ts`, Türkçe: `bekliyor` "Başvurun alındı / yönetici onayı bekleniyor", `reddedildi`, `kayitli_degil` "Bu Gmail ile kayıt bulunamadı, kayıt ol", `iptal`, `hata`, `baska_hesapta`, `baglandi`).

- [ ] **Step 1: Failing tests:** `sonucMesaji` her değer için dolu ve farklı başlık; `KayitEkrani`: ad boş veya rol seçilmemişken düğme pasif; geçerli girişte `registerWithGoogle('Ayşe Yılmaz','doktor')` çağrılır; sonuç `kayit_alindi` ise "Başvurun alındı" kartı görünür ve giriş ekranına dönüş düğmesi vardır; `iptal` mesajı gösterilir.
- [ ] **Step 2:** FAIL. **Step 3:** `giris.tsx`'te "Google ile giriş" etkinleşir (`loginWithGoogle` sonucu `tamam` değilse `sonucMesaji` ile gösterilir; `kayitli_degil` kayıt ekranına yönlendiren bağlantı sunar), altında "Hesabın yok mu? Google ile kayıt ol" → `/kayit`. **Step 4:** `npx jest src/features/kayit` + `npx tsc --noEmit` PASS. **Step 5: Commit** `feat(mobil): Google giriş ve kayıt ekranları`.

---

### Task 8: Yönetici onay bölümü ve Ayarlar'da Google bağlama

**Files:**
- Modify: `mobile/src/features/admin/KullanicilarEkrani.tsx`, `mobile/src/api/hooks.ts` (`useKullanicilar` artık `{kullanicilar, bekleyen_sayisi}` döner; `useKullaniciKarari`), `mobile/src/features/ayarlar/AyarlarEkrani.tsx`, sekme rozeti (`mobile/app/(tabs)/_layout.tsx`, `mobile/src/lib/roleTabs.ts`)
- Test: `mobile/src/features/admin/__tests__/KullanicilarEkrani.test.tsx`, `mobile/src/features/ayarlar/__tests__/AyarlarEkrani.test.tsx`

**Interfaces:**
- Consumes: Task 5 uç noktaları, Task 6 `runGoogleFlow`, `refreshUser`.
- Produces: `useKullanicilar(): UseQueryResult<{ kullanicilar: Kullanici[]; bekleyen_sayisi: number }>`; `useKullaniciKarari(): { onayla(id: number, rol: Rol): Promise<void>; reddet(id: number): Promise<void> }` (başarıda `['kullanicilar']` sorgusunu geçersiz kılar).

- [ ] **Step 1: Failing tests:** `KullanicilarEkrani`: bekleyen varsa "Onay bekleyenler" bölümü ad, e-posta, istenen rolle görünür; "Onayla" seçili rolle `POST …/onayla` çağırır (varsayılan istenen rol); "Reddet" `…/reddet` çağırır; bekleyen yoksa bölüm yok; aktif/reddedilen kullanıcılar listede durum etiketiyle. `AyarlarEkrani`: Google bağlı değilse "Bağla" düğmesi `runGoogleFlow(client,'bagla')` çağırır ve `baglandi` sonrası `refreshUser`; bağlıysa e-posta gösterilir.
- [ ] **Step 2:** FAIL. **Step 3:** Uygula; yönetici sekmesine `bekleyen_sayisi > 0` rozeti. Mevcut `useKullanicilar` kullanıcılarını (ör. `KullanicilarEkrani`) yeni dönüş biçimine uyarla. **Step 4:** Tam mobil paket `npm test` + `npx tsc --noEmit` PASS. **Step 5: Commit** `feat(mobil): yönetici onay bölümü ve Google hesabı bağlama`.

---

### Task 9: Arayüz eksik listesi (yalnız denetim, düzeltme yok)

**Files:**
- Create: `docs/arayuz_eksik_listesi.md`

**Interfaces:** Yok (belge). Sonraki düzeltmeler Betül'ün önceliğinden sonra ayrı plana girer.

- [ ] **Step 1:** `mobile/app/**` ve `mobile/src/features/**` içindeki her ekranı şu ölçütlerle gözden geçir ve tablo yap (ekran, bulgu, önem: yüksek/orta/düşük): boş/yükleniyor/hata durumu var mı; bağlı olmayan ya da "yakında" yazan düğme; erişilebilirlik etiketleri; koyu/açık tema kontrastı; klavye ve küçük ekran taşması; tutarsız metin/terim; rol bazlı sekmelerde eksik ekran; ayarlar ve çıkış akışı; README'deki "Aşama 2" açık işleri.
- [ ] **Step 2:** Mümkünse `npx expo start` ile ekranları çalıştırıp doğrula; çalıştırılamayanları "kodda görüldü, çalıştırılmadı" diye işaretle.
- [ ] **Step 3:** Betül'e kısa özet ver, öncelik sor. **Step 4: Commit** `docs: mobil arayüz eksik listesi`.

---

### Task 10: Google Cloud kurulum kılavuzu ve Oracle taşıma kontrol listesi

**Files:**
- Create: `docs/google_oauth_kurulum.md`, `docs/oracle_tasima_kontrol_listesi.md`

**Interfaces:** Yok (belge).

- [ ] **Step 1: `google_oauth_kurulum.md`** Betül için adım adım: Google Cloud projesi aç → OAuth onay ekranı (Dış, test modunda) → test kullanıcılarına Gmail adreslerini ekle → "OAuth istemci kimliği" tipi **Web uygulaması** → yetkili yönlendirme adresi tam olarak `<TRSM_PUBLIC_URL>/api/m/google/geri` (Oracle: `https://trsm-sunucu.tail42dcb3.ts.net/api/m/google/geri`) → istemci kimliği/sırrı sunucudaki `systemd` ek ayar dosyasına (`chmod 600`), repoya ve sohbete yazma. Canlıya geçişte onay ekranı yayını ve kendi alan adı gereksinimi (Google `ts.net`'i doğrulamaz) not edilir; `ts.net` adresinin test modunda kabul edilip edilmediği ilk denemede doğrulanacak.
- [ ] **Step 2: `oracle_tasima_kontrol_listesi.md`** (yalnız belge; taşımanın kendisi AYRI, Betül'ün açık onayıyla): yedek (`pg_dump` + `ocr.py.bak`), `rsync` (AGENTS.md §6 komutu; `mobile/` hariç), `uv sync` ( `google-auth` dahil), `systemctl restart trsm` ile şema otomatik güncellemesi, sahte veriyi yeni tablolara yeniden üretme (AGENTS.md §6 betikleri) ve `seed_mobile_users`, `trsm.service.d/google.conf` (`TRSM_GOOGLE_CLIENT_ID`, `_SECRET`, `TRSM_PUBLIC_URL`, `TRSM_GOOGLE_IZINLI_ALAN`), mobil `.env` adresi, sunucuda tam test paketi, uçtan uca kontrol (giriş, kayıt, onay), geri dönüş planı, AGENTS.md/HANDOFF.md güncelleme.
- [ ] **Step 3: Commit** `docs: Google OAuth kurulum kılavuzu ve Oracle taşıma kontrol listesi`.

---

### Task 11: Oracle'a taşıma ve uçtan uca doğrulama (KAPI: Betül'ün açık onayı)

**Files:** Sunucuda: kod, `trsm.service.d/google.conf`; yerelde: AGENTS.md, HANDOFF.md.

**Interfaces:** Task 10 kontrol listesi.

- [ ] **Step 1:** Betül'e "taşımaya başlıyorum" diye sor ve Google Cloud istemcisinin hazır olduğunu doğrula. Onay yoksa dur.
- [ ] **Step 2:** Kontrol listesini sırayla uygula; her adımın çıktısı (yalnız sayılar/durumlar) rapor edilir.
- [ ] **Step 3:** Uçtan uca: Expo Go ile test Gmail'i kayıt → "onay bekliyor" → admin onayı → giriş; reddedilen hesap girişi engellenir. Sonuçları raporla; AGENTS.md ve HANDOFF.md güncelle.
- [ ] **Step 4: Commit** (belgeler) `docs: Oracle taşıma sonucu`.
