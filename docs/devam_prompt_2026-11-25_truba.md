# Devam notu: TRUBA GPU denemesi (25.11.2026)

Yeni bir Claude oturumuna şunu söyle: "`docs/devam_prompt_2026-11-25_truba.md` dosyasını oku ve oradan devam edelim." Önce `CLAUDE.md`, `AGENTS.md`, `HANDOFF.md` okunur (gizlilik kuralı: gerçek hasta verisi okunmaz, yazdırılmaz).

## Amaç
Qwen3.5 9B'yi Oracle CPU sunucusunda (~2,9 token/sn, OCR sayfa başı 6,5–10,5 dk) çalıştırmak yerine, danışmanın verdiği TRUBA (TÜBİTAK ULAKBİM) hesabındaki GPU'larda çalıştırmak. Yalnız **sahte veri**.

## Şu ana kadar olanlar
- Atama/hemşire işi (11 görev) tamam, 564 Python + 107 mobil test geçti. Konu anlatımı: `docs/hasta_doktor_atama_konu_anlatimi.md`. Commit `c0534f6`.
- TRUBA girişi yapıldı: Tunnelblick (OpenVPN) ile VPN, sonra `ssh KULLANICI@172.16.6.11` (arf-ui1; 172.16.6.12–15 de var). VPN dosyası TRUBA sayfasından ("OpenVPN genel yapılandırma dosyası", `.ovpn`). `openvpn.net` bu ağda engelli, Tunnelblick GitHub'dan indirildi. Tunnelblick'in "IP değişmedi" uyarısı normal (split tunnel).
- Hesap: Slurm hesap adı = kullanıcı adı, kuyruk kısıtı yok. `#SBATCH -A` değerini betikte `sed -i 's/KULLANICI_ADI/'"$USER"'/'` ile koyuyoruz.
- **`sbatch` yalnız `/arf/scratch/...` altından çalışır.** İş klasörü: `/arf/scratch/$USER/trsm_deneme` (betikler orada: `gpu_test.sh`, `ollama_kurulum.sh` (başarısız eski), `ollama_test.sh`). Scratch 30 gün sonra silinir, yedek yok.
- Kuyruklar: `akya-cuda` (4×V100 16 GB/sunucu, GPU başına 10 CPU, en fazla 3 gün), `barbun-cuda` (2×P100 16 GB, GPU başına 20 CPU, 3 gün), `debug` (4 saat, karışık, GPU'lu düğümler dahil). `kolyoz-cuda` ve `palamut-cuda` (H100/H200/A100) kısıtlı erişim. Hesabın bunlara yetkisi bilinmiyor.
- GPU node'unda **internet var** (ollama.com ve huggingface.co `HTTP/2 200`). GPU node'unda `zstd` yok gibi, giriş node'unda var.
- Ollama kuruldu: `/arf/scratch/$USER/ollama/bin/ollama` (0.40.18), indirme adresi `https://ollama.com/download/ollama-linux-amd64.tar.zst` (`.tgz` 404). Model `qwen3.5:9b` `/arf/scratch/$USER/ollama/models` içinde.
- **Hız testi:** akya3, `CUDA_VISIBLE_DEVICES=2`, V100 16 GB. İlk istek 51,2 token/sn (yükleme 10,6 sn), sonra **64,5 token/sn**. Oracle'a göre ~22 kat hızlı. Kuyrukta ~6 dk bekledi.
- GPU node'unda nvidia-smi 4 GPU'yu da gösteriyor; başkalarının işleri de var. Yalnız Slurm'un verdiği GPU'yu kullan (`CUDA_VISIBLE_DEVICES`).
- Yerel Mac'te Ollama'da yalnız `qwen3.5:4b` ve `qwen2.5:3b` var.
- Hoca için rapor: `docs/truba_oracle_karsilastirma_raporu.md`. Adım adım kayıt: `docs/truba_deneme_rehberi.md`.

## Sıradaki adımlar (sırayla)
1. VPN'i aç (Tunnelblick), `ssh KULLANICI@172.16.6.11`, `cd /arf/scratch/$USER/trsm_deneme`. Önce `ls` ve `squeue -u $USER` (açık iş kalmış mı, kalmışsa `scancel`). Scratch 30 gün dolmadıysa dosyalar yerinde, dolduysa Ollama ve modeli yeniden indir (Adım: `ollama_test.sh`).
2. **Servis işi:** `ollama_servis.sh` (debug, 1 GPU, 10 CPU, 2 saat; `OLLAMA_HOST=127.0.0.1:11434`, `OLLAMA_CONTEXT_LENGTH=8192`, `OLLAMA_KEEP_ALIVE=-1`, modeli ön yükler, `wait` ile açık kalır). Betik bu oturumda gönderilmedi, sohbette heredoc olarak verildi; yeniden yazılacak. `sbatch`, `R` olunca `cat ollama_servis_*.out` ile `NODE:` adını al.
3. **Tünel** (Mac'te yeni sekme, VPN açık): `ssh -N -L 11435:127.0.0.1:11434 -J KULLANICI@172.16.6.11 KULLANICI@NODE_ADI`. Test: `curl -s localhost:11435/api/tags`. Çalışmazsa (GPU node'una SSH kapalı olabilir): Ollama'yı node'da `0.0.0.0` ile dinlet, tüneli `arf-ui1` üzerinden node adresine kur (yalnız sahte veriyle; kümedeki herkes erişebilir).
4. **Projeyi bağla:** yerel sunucu `OLLAMA_HOST=http://127.0.0.1:11435 TRSM_OCR_MODEL=qwen3.5:9b TRSM_LLM_MODEL=qwen3.5:9b TRSM_LLM_THINK=false TRSM_OLLAMA_TIMEOUT=300 TRSM_HOST=0.0.0.0 uv run python demo_server.py`. Mobil `mobile/.env` şu an yerel Mac IP'sini gösteriyor (`EXPO_PUBLIC_API_URL=http://<Mac IP>:8765`; adres Wi-Fi değişince değişir, `ipconfig getifaddr en0`).
5. **OCR süresini ölç** (sahte bir sayfa, uydurma metin; gerçek sayfa değil). Sonucu `docs/truba_oracle_karsilastirma_raporu.md` tablosuna ve HANDOFF'a yaz.
6. TRUBA desteğine (`grid-teknik@ulakbim.gov.tr`) sor: dışarıdan istek alan servis çalıştırmak serbest mi, sürekli çalışması için uygun yöntem, kişisel veri politikası.
7. Karar: yalnız Oracle / Oracle + TRUBA GPU / toplu işlerde TRUBA.

## 26.11.2026 oturumu: servis işi kuyruktan çıkmadı, iptal edildi
- Kullanıcı adı `gsariman`. VPN, SSH girişi ve betik kopyalama çalıştı. Scratch'te `ollama` ve model yerinde.
- Servis betiği: `scripts/truba/ollama_servis.sh` (akya-cuda, `-N 1 -n 1 --cpus-per-task=10`, 2 saat). `akya-cuda` "her 10 çekirdeğe 1 GPU" kuralı nedeniyle `-N 1 -n 1` olmadan `sbatch` reddediyor.
- `debug` kuyruğu dolu: tahmini başlangıç ertesi gün 12:00. `akya-cuda`'ya gönderilen iş (7069951) uzun süre `PD (Priority)` kaldı, tahmin `N/A`. `akya3`'te 40 çekirdeğin 38'i ayrılmıştı (boş 2); işin 10 çekirdek istemesi neden olabilir (doğrulanmadı, `sinfo -N -p akya-cuda -o "%N %T %C"` çıktısı alınmadı). `barbun-cuda` neredeyse tamamen dolu.
- İş proje sahibi kararıyla iptal edildi. Tünel, projeyi bağlama ve OCR ölçümü yapılmadı.
- Bir sonraki deneme için fikirler: kuyruğun daha boş olduğu saatte denemek; `sinfo -N -p akya-cuda -o "%N %T %C"` ile boş çekirdeğe bakmak; `debug` kuyruğunda 4 çekirdekle denemek (OCR süresi etkilenebilir, raporda not edilmeli); süreyi 1 saate indirmek (backfill).

## Kurallar
- Gerçek hasta verisi hiçbir ortama taşınmaz, okunmaz (KVKK, etik onay yok).
- TRUBA kullanıcı adı, şifre, VPN dosyası ve SSH anahtarı sohbete yazılmaz.
- Giriş node'unda (arf-ui1) ağır iş çalıştırılmaz; her şey `sbatch` ile. İş bitince `scancel`.
- Always Free sınırı Oracle için hâlâ geçerli; Upgrade'e basılmaz.

## Bilinmeyenler
OCR GPU süresi; SSH tünelinin çalışıp çalışmadığı; hesabın `kolyoz-cuda`/`palamut-cuda` yetkisi; servis çalıştırma politikası; kuyruk bekleme süresinin değişkenliği.

## Commitsiz dosyalar
`docs/truba_deneme_rehberi.md`, `docs/truba_oracle_karsilastirma_raporu.md`, bu dosya. `mobile/.env` yerel adresi gösteriyor (git yok sayıyor).
