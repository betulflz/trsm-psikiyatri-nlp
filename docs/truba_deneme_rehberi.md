# TRUBA Deneme Rehberi (sahte veriyle)

Amaç: Qwen3.5 9B modelini TRUBA'nın GPU'lu node'larında çalıştırıp (1) çalışıyor mu, (2) ne kadar hızlı, (3) projemiz buna bağlanabilir mi sorularını cevaplamak.

> **Doğruluk uyarısı:** TRUBA'nın resmi dokümanına (docs.truba.gov.tr) araçlarım sertifika hatası yüzünden ulaşamadı. Aşağıdaki adımlar standart Slurm/HPC pratiğine dayanıyor. TRUBA'ya özgü olanlar (adresler, kuyruk adları, limitler, internet erişimi) **"DOĞRULA"** ile işaretli. Takıldığında önce resmi dokümana, olmazsa `grid-teknik@ulakbim.gov.tr` adresine yaz.

## TRUBA'nın hocaya gönderdiği resmi bilgilendirme (özet)

- TRUBA **batch tabanlı** bir sistem: kullanıcı arayüz sunucusuna bağlanılır, iş kuyruğa gönderilir, hesaplama sunucularında çalışır.
- Arayüz sunucularına bağlanmak için **VPN zorunlu** (OpenVPN, TRUBA kullanıcı adı ve şifresiyle): https://docs.truba.gov.tr/2-temel_bilgiler/openvpn_installation/openvpn_info.html
- VPN açıkken SSH ile bağlanılır: https://docs.truba.gov.tr/1-kaynaklar/arf/arf_baglanti.html (bağlantı adresleri web sitesi değil, tarayıcıdan açılmaz, terminal gerekir) ve https://docs.truba.gov.tr/2-temel_bilgiler/ssh_baglanti/index.html
- **Kuyruk bilgisi:** https://docs.truba.gov.tr/1-kaynaklar/arf/arf_kuyruk_bilgisi.html ve https://docs.truba.gov.tr/1-kaynaklar/arf_acc/arf_acc_kuyruk_bilgisi.html (GPU'lu kuyruklar büyük olasılıkla ARF ACC sayfasında)
- **Depolama:** https://docs.truba.gov.tr/1-kaynaklar/arf/arf_depolama_kaynaklari.html ve https://docs.truba.gov.tr/1-kaynaklar/arf_acc/arf_acc_depolama_kaynaklari.html
- **Uyarılar:** arayüz sunucusunda iş çalıştırmak hesabın **geçici olarak askıya alınmasına** yol açabilir. Dosya sistemleri **kalıcı depolama değildir**, verinin yedeği kullanıcının sorumluluğundadır (kendi bilgisayarında kod ve modelin kopyası kalsın).
- Sertifikaya gerek yok (yalnız EGI/PRACE/EUDAT için). Sorunlar için **`grid-teknik@ulakbim.gov.tr`** (e-postada standart bilgileri eksiksiz ver: https://docs.truba.gov.tr/0-truba/truba_iletisim.html).

Bu sayfaları **tarayıcıda sen oku**. Benim araçlarım sitenin sertifikasından dolayı açamadı. Önemli kısımları (giriş adresi, GPU'lu kuyruk adları, süre sınırları, depolama dizinleri) metin olarak yapıştırırsan rehberi buna göre kesinleştiririm. Giriş bilgilerini yapıştırma.

## Altın kurallar

1. **Yalnız sahte veri.** Gerçek hasta verisi, `*.db`, `data/symptom_index.npz`, hasta PDF'leri TRUBA'ya gitmez. Test için kendi uydurduğun, basılı/sahte bir sayfa kullan.
2. **Şifre, anahtar ve kullanıcı adını** kimseye (Claude dahil) yazma, ekran görüntüsü paylaşma.
3. **Giriş (login) node'unda ağır iş çalıştırma.** Modeli çalıştırmak, indirmek dışındaki her şey `sbatch`/`srun` ile GPU node'unda yapılır. Login node ortak kullanılır, ağır iş hesabının askıya alınmasına yol açabilir.
4. Her adımın çıktısını bir deneme defterine yaz (aşağıda şablon var). Sonuçlar mimariyi belirleyecek.

---

## Aşama 0 — Hazırlık (bilgisayarında, bağlanmadan önce)

Hocadan şunları iste (gelen mesajı başka yere kopyalama):
- Kullanıcı adı ve parola (ya da SSH anahtarı).
- **Proje/hesap adı** (Slurm `-A` değeri). Çoğu kümede iş göndermek için zorunlu.
- Hangi **kuyruklara** (partition) yetkin olduğu. GPU'lu kuyruk adları: `akya-cuda`, `barbun-cuda`, `palamut-cuda` ve yeni ARF ACC sistemi (H100/H200). DOĞRULA: hesabın hangisine yetkili.
- Giriş adresi: resmi ARF Bağlantı sayfasında `arf-ui1`…`arf-ui5` (IP: 172.16.6.11 … 172.16.6.15). Bunlar VPN içinden erişilen adresler, hocanın hesabıyla hepsi aynı işi görür.

Kendi bilgisayarında kontrol:
```bash
ssh -V          # SSH kurulu mu
ls ~/.ssh       # varolan anahtarlar
```
Parolalı giriş yerine anahtar tercih ediliyorsa:
```bash
ssh-keygen -t ed25519 -f ~/.ssh/truba.key      # parola koy
```
Public anahtarı (`truba.key.pub`) ne şekilde yükleyeceğini destek ya da doküman söyler. DOĞRULA. Oracle anahtarının üstüne yazma.

## Aşama 1 — VPN ve ilk giriş

**1.1 VPN.** Üniversite ağında (ULAKNET) değilsen, kaynaklara göre önce OpenVPN gerekiyor. DOĞRULA: TRUBA "OpenVPN Bağlantısı" sayfası. Genelde bir `.ovpn` dosyası ve kullanıcı adı/parola verilir. Linux/Mac'te yönetici yetkisi gerekebilir.

**1.2 SSH.** (Resmi sayfa: `ssh <kullanici-adiniz>@<ip-adresi>`. IP'ler: arf-ui1 = 172.16.6.11, arf-ui2 = .12, arf-ui3 = .13, arf-ui4 = .14, arf-ui5 = .15. Biri doluysa ya da yanıt vermiyorsa diğerini dene. Örnek: `ssh KULLANICI@172.16.6.11`. Bu adresler yalnız VPN açıkken çalışır, tarayıcıdan açılmaz.)
```bash
ssh KULLANICI_ADI@GIRIS_ADRESI
# ya da anahtarla:
ssh -i ~/.ssh/truba.key KULLANICI_ADI@GIRIS_ADRESI
```
İlk bağlantıda sunucu parmak izi sorulur: `yes` de. Parmak izini resmi dokümandakiyle karşılaştırabilirsen daha iyi.

**1.3 İlk parolayı değiştir** (zorunlu tutuluyorsa). Komutu giriş ekranı söyler (`passwd` ya da portal).

**1.4 Ortamı tanı.** Girince şunları çalıştır ve çıktıları deftere yaz:
```bash
whoami; hostname; groups      # kim, hangi makine, hangi gruplar
pwd; echo $HOME               # ev dizini
df -h $HOME                   # disk alanı
quota -s 2>/dev/null          # kota (varsa)
uname -m                      # işlemci mimarisi (x86_64 beklenir)
```
Dikkat: Oracle sunucusu ARM'dı, TRUBA büyük olasılıkla `x86_64`. Yani Ollama'nın **linux-amd64** sürümü gerekir.

**1.5 Kuyrukları ve yetkiyi gör.**
```bash
sinfo                                   # tüm kuyruklar ve node durumları
sinfo -o "%P %a %l %D %G"               # kuyruk, durum, süre sınırı, node sayısı, GPU
sacctmgr show assoc user=$USER format=account,partition,qos%30   # hangi hesap/kuyruk
squeue -u $USER                         # benim işlerim (boş olmalı)
```
- `%l` = en uzun süre. `%G` = GPU bilgisi. Hangi kuyrukta kaç GPU olduğunu buradan okursun.
- `sacctmgr` çalışmazsa hocaya "hangi hesap adıyla iş göndereceğimi" sor.

## Depolama kuralları (resmi ARF Depolama sayfası)

| Dizin | Ne için | Dikkat |
|---|---|---|
| `/arf/home/$USER` | Betikler, ayar dosyaları, **küçük** uygulama kurulumları | Büyük veri ve yoğun I/O olmaz. **Yedeklenmez.** |
| `/arf/scratch/$USER` | Aktif hesaplama, geçici çıktı, büyük dosyalar | **En fazla 30 gün**, sistem otomatik temizler. |

- Kota: her ikisinde kullanıcı başına **2 TB** ve **500 bin dosya (inode)**. Aşılırsa yeni dosya oluşturamaz, iş başlatamazsın.
- **Otomatik yedekleme yok.** Önemli her şey kendi bilgisayarında da dursun (kod, betikler, model dosyası).
- **`/arf` üzerinde conda, miniconda, pip ile paket kurma.** Binlerce küçük dosya yaratıp sistemi yavaşlattığı için yasak benzeri bir uyarı var. Bizim için sorun değil: Ollama tek bir binary ve model tek büyük dosya. Python paketi gerekirse `module load` ya da konteyner kullan.
- Modeli (≈6 GB) **`/arf/scratch/$USER/ollama/models`** altında tut, ama 30 gün sonra silinir. Silinirse Mac'ten ya da internetten yeniden getirirsin.
- Dosya aktarımı için resmi "Dosya Transferi" bölümüne bak (scp/rsync, VPN açıkken).

> **Gerçek hatadan öğrenildi (25.11.2026):** `sbatch`, işi **`/arf/scratch/` altındaki bir dizinden** göndermeni şart koşuyor. Ev dizininden (`~`) gönderirsen şu hata gelir: `Lutfen islerinizi /arf/scratch/ dizini altinda calistiriniz` ve `Job violates accounting/QOS policy`. Bu yüzden iş klasörü `/arf/scratch/$USER/trsm_deneme` olmalı, betikleri oradan `sbatch` ile gönder.

## Aşama 2 — İlk GPU işi (`nvidia-smi`)

Dizin aç:
```bash
mkdir -p /arf/scratch/$USER/trsm_deneme && cd /arf/scratch/$USER/trsm_deneme
```
`gpu_test.sh` dosyası (kuyruk adını ve `-A` değerini kendininkilerle değiştir):
```bash
#!/bin/bash
#SBATCH -J gpu_test
#SBATCH -A HESAP_ADI
#SBATCH -p akya-cuda
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=10
#SBATCH --time=00:10:00
#SBATCH -o gpu_test_%j.out
#SBATCH -e gpu_test_%j.err

hostname
nvidia-smi
```
Notlar:
- **Resmi ARF ACC kuyruk sayfasından doğrulandı (son güncelleme 18.08.2025):**
  - `kolyoz-cuda` (H100: 24 sunucu, sunucu başı 4×H100 80 GB; H200: 48 sunucu, sunucu başı 4×H200 141 GB) ve `palamut-cuda` (9 sunucu, sunucu başı 8×A100 80 GB). İşletim sistemi Rocky Linux 9.4.
  - **Erişim politikası:** `kolyoz-cuda` ve `palamut-cuda` yalnızca araştırma merkezlerinin altyapı projelerine ve ULAKBİM ile sözleşmeli projelere açık. **Diğer kullanıcılar için `barbun-cuda` ve `akya-cuda` önerilir.** Hocanın hesabı hangisine yetkili, `sacctmgr` ve ilk deneme gösterecek.
  - Her iki ACC kuyruğunda iş için **en az 16 çekirdek ve en az 1 GPU** istenmeli. GPUsuz iş çalışmaz. Çok GPU için GPU başına 16 çekirdek ve katları.
  - `kolyoz-cuda`'da GPU tipini `-C H100` ya da `-C H200` ile seçersin.
  - Kuyruğun güncel durumu için `cuda-ui` arayüzünde: `scontrol show partition=<kuyruk_adi>`.
- **Resmi GPU Kılavuzu'ndan doğrulandı:** `akya-cuda` sunucu başına **4×V100**, GPU başına **10 CPU** (`--cpus-per-task = 10 × GPU sayısı`). `barbun-cuda` sunucu başına **2×P100**, GPU başına **20 CPU**. `palamut-cuda` 8×A100, GPU başına 16 CPU. `kolyoz-cuda` H100/H200, GPU başına 16 CPU. `--gres=gpu:n` değeri sunucu başına GPU sayısıdır.
- **Bellek notu:** V100 ve P100 genelde 16 GB (V100 için 32 GB da olabilir). 9B model 4-bit'te yaklaşık 6–7 GB tuttuğu için sığar. Tam GPU belleğini `nvidia-smi` çıktısından gör. V100/P100, A100/H100'den yavaştır. Bu yüzden hız testi (Aşama 4) önemli.
- **ARF kuyruk sayfasından doğrulandı (son güncelleme 24.12.2025):**
  - `akya-cuda`: sunucu başına 4×V100 **16 GB** (NVLink), 384 GB RAM, en az **10 çekirdek + 1 GPU**, en fazla **3 gün**. `/tmp` altında 1,4 TB NVMe disk.
  - `barbun-cuda`: 2×P100 16 GB, en az **20 çekirdek + 1 GPU**, en fazla **3 gün**.
  - **`debug` kuyruğu:** kısa test işleri için, en fazla **4 saat**, karışık sunucular (akya-cuda ve barbun-cuda dahil). **İlk denemeleri `-p debug` ile yap**, bekleme genelde kısadır (tahmin). Sonra gerçek kuyruğa geç. Kullanım detayı resmi "İnteraktif İş Çalıştırma" sayfasında.
  - GPU kuyruklarında **yalnız GPU kullanan işler** çalışır. Bellek ve süre sınırını aşan iş otomatik sonlandırılır.
  - Güncel durum için arayüzde: `scontrol show partition=<kuyruk_adi>`.
- **Model belleği:** 16 GB GPU'ya 9B model (4-bit ≈ 6–7 GB) rahat sığar. Hız için modeli işin başında scratch'ten `/tmp`'ye (NVMe) kopyalayıp oradan yükle.
- Yetkin olmayan kuyruğa gönderirsen "invalid account/partition" hatası alırsın. Bu bilgi vericidir, zararsız.

Resmi örneğe uygun **kolyoz-cuda (H100)** betiği (yetkin varsa):
```bash
#!/bin/bash
#SBATCH -p kolyoz-cuda
#SBATCH -A HESAP_ADI
#SBATCH -J gpu_test
#SBATCH -N 1
#SBATCH -n 1
#SBATCH -c 16
#SBATCH --gres=gpu:1
#SBATCH -C H100
#SBATCH --time=0-00:10:00
#SBATCH -o gpu_test_%j.out

hostname
nvidia-smi
```
(Resmi sayfadaki örnekte `--gres=gpu:1` satırı görünmüyordu. Sayfa "en az 1 GPU talep edilmeli" dediği için ben ekledim. Çalışmazsa sayfadaki örneği birebir kullan.)

Hızlı geçici disk: kolyoz-cuda sunucularında `/tmp` altında 7 TB NVMe, palamut-cuda'da `/localscratch` altında 12 TB NVMe var. Geçicidir, iş bitince silinir. Model dosyasını kalıcı yerde (ev ya da proje dizini) tut, çalışırken buraya kopyalamak hız kazandırır.

Çalıştır ve izle:
```bash
sbatch gpu_test.sh          # "Submitted batch job 12345" yazar
squeue -u $USER             # PD = sırada, R = çalışıyor
cat gpu_test_12345.out      # bitince çıktı (12345 yerine kendi iş numaran)
scancel 12345               # istersen iptal
```
**Deftere yaz:** GPU modeli (örn. V100/A100/H100), GPU belleği (GB), kuyrukta bekleme süresi.
**Neden önemli:** 9B model 4-bit halinde yaklaşık 6–7 GB bellek ister. GPU belleği 16 GB ve üstüyse rahatça sığar.

**İnteraktif deneme (elle komut yazabilmek için):**
```bash
srun -A HESAP_ADI -p akya-cuda --gres=gpu:1 --cpus-per-task=10 --time=00:30:00 --pty bash
# artık GPU node'undasın:
nvidia-smi
exit      # işin bitince MUTLAKA çık, yoksa GPU'yu boş yere tutarsın
```

## Aşama 3 — Yazılım ve internet erişimi testi (en kritik aşama)

Bu aşamanın sonucu, sonraki adımların hangisini izleyeceğini belirler.

**3.1 Mevcut yazılımlar:**
```bash
module avail 2>&1 | head -50       # hazır modüller
module avail 2>&1 | grep -i -E "apptainer|singularity|python|conda|cuda"
which python3 conda apptainer singularity curl wget
```

**3.2 İnternet testi, iki yerde:**
```bash
# a) giriş node'unda
curl -sI --max-time 10 https://ollama.com | head -1
curl -sI --max-time 10 https://huggingface.co | head -1

# b) GPU node'unda (sbatch ile ya da interaktif srun içinde)
curl -sI --max-time 10 https://ollama.com | head -1
```
Sonuç tablosu (deftere yaz):

| Yer | ollama.com | huggingface.co |
|---|---|---|
| Giriş node'u | ? | ? |
| GPU node'u | ? | ? |

- `HTTP/2 200` (ya da 301/302) = erişim var. Zaman aşımı/boş = yok. Bir proxy ayarı varsa doküman söyler, DOĞRULA.
- **Hiçbirinde internet yoksa** model dosyasını başka yoldan getireceğiz (Yol C).

## Aşama 4 — Ollama'yı çalıştırma

Hangi yol? Aşama 3 sonucuna göre:

| Durum | Yol |
|---|---|
| Giriş node'unda internet var | **Yol A** (Ollama'yı indirip model çekmek kolay) |
| İnternet yok ama Apptainer var | **Yol B** (konteyner) |
| İnternet hiç yok | **Yol C** (her şeyi kendi bilgisayarından `scp` ile taşı) |

### Yol A — Ollama'yı ev dizinine kur (sudo gerekmez)

Giriş node'unda (indirme hafif iştir, ama kota ve politika için DOĞRULA):
```bash
mkdir -p ~/ollama && cd ~/ollama
curl -L https://ollama.com/download/ollama-linux-amd64.tgz -o ollama.tgz
tar -xzf ollama.tgz            # ~/ollama/bin/ollama oluşur
export PATH=$HOME/ollama/bin:$PATH
ollama --version
```
Modelleri ev dizininde kota yetmezse **scratch/çalışma dizinine** koy (DOĞRULA: TRUBA'da hangi dizin geniş alan veriyor). 9B model yaklaşık 6 GB.
```bash
export OLLAMA_MODELS=/arf/scratch/$USER/ollama/models
```
Modeli **çekmek için sunucu çalışmalı**. En güvenlisi GPU node'unda yapmak (aşağıdaki betik). Giriş node'unda ağır iş çalıştırmamak için modeli GPU işinin içinde çek.

**`ollama_servis.sh`:**
```bash
#!/bin/bash
#SBATCH -J ollama
#SBATCH -A HESAP_ADI
#SBATCH -p akya-cuda
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=10
#SBATCH --time=02:00:00
#SBATCH -o ollama_%j.out

export PATH=$HOME/ollama/bin:$PATH
export OLLAMA_MODELS=/arf/scratch/$USER/ollama/models
export OLLAMA_HOST=0.0.0.0:11434       # node içinde dinle
export OLLAMA_KEEP_ALIVE=-1            # model bellekte kalsın

echo "NODE: $(hostname)"
nvidia-smi --query-gpu=name,memory.total --format=csv

ollama serve > ollama_serve_$SLURM_JOB_ID.log 2>&1 &
sleep 15

# Model yoksa çek (internet gerekir; yoksa Yol C)
ollama list | grep -q "qwen3.5:9b" || ollama pull qwen3.5:9b

# Hız testi: UYDURMA bir metinle
ollama run qwen3.5:9b --verbose "Merhaba, bana kısaca kendini tanıt." 2>&1 | tail -15

# İşi canlı tut (tünelle bağlanmak için), süre dolana kadar
wait
```
- `--verbose` çıktısındaki **`eval rate: ... tokens/s`** değeri üretim hızıdır. Oracle'da 2,9 token/sn idi. GPU'da onlarca-yüzlerce beklenir.
- `NODE: ...` satırı çıktı dosyasında görünür. **O adı not et**, tünel için lazım.

Gönder ve izle:
```bash
sbatch ollama_servis.sh
squeue -u $USER
tail -f ollama_12345.out        # NODE adı ve hız burada
```

### Yol B — Apptainer ile
```bash
module load apptainer 2>/dev/null || which apptainer       # DOĞRULA
apptainer pull ollama.sif docker://ollama/ollama            # internet gerekir
```
GPU işinin içinde:
```bash
apptainer exec --nv ollama.sif ollama serve &
```
`--nv` GPU'yu konteynere geçirir. Model dizinini `--bind` ile bağla. Bazı kümelerde Apptainer yalnız GPU node'unda ya da modülle gelir. DOĞRULA.

### Yol C — İnternet yok: modeli kendi bilgisayarından taşı
Mac'inde (9B model burada **çalışmaz** ama **indirilebilir**, 6 GB disk yeter):
```bash
ollama pull qwen3.5:9b
ls ~/.ollama/models              # blobs ve manifests klasörleri
tar -czf modeller.tgz -C ~/.ollama models
scp modeller.tgz KULLANICI@172.16.6.11:/arf/scratch/KULLANICI/
```
Ollama programını da (`ollama-linux-amd64.tgz`) Mac'ten indirip aynı şekilde `scp` ile gönder. Sunucuda `tar -xzf` ile aç ve `OLLAMA_MODELS` o dizine baksın. Hem Mac'te hem TRUBA'da aynı Ollama sürümü olması iyi olur.

## Aşama 5 — Projeyi bağlama (SSH tüneli)

Güzel haber: proje zaten uzaktaki Ollama'yı destekliyor. [trsm/ollama_support.py](../trsm/ollama_support.py) adresi `OLLAMA_HOST` ortam değişkeninden okuyor. **Kod değişikliği gerekmiyor.**

Fikir: TRUBA'daki GPU node'una kendi bilgisayarından bir tünel aç, projeyi tünele yönlendir.

1. `ollama_servis.sh` işi çalışırken `NODE` adını al (örn. `gpu-n123`).
2. Mac'te yeni bir terminalde (açık kalmalı). Yerelde Ollama zaten 11434'te çalıştığı için tüneli **11435**'e bağla:
   ```bash
   ssh -N -L 11435:NODE_ADI:11434 KULLANICI@GIRIS_ADRESI
   ```
3. Başka terminalde tünelin çalıştığını kontrol et:
   ```bash
   curl -s localhost:11435/api/tags | head -c 300
   ```
   `qwen3.5:9b` listede çıkmalı.
4. Sunucuyu uzaktaki Ollama'ya bağlayarak başlat:
   ```bash
   cd /Users/betulfiliz/TRSM_Bitirme
   OLLAMA_HOST=http://127.0.0.1:11435 \
   TRSM_HOST=0.0.0.0 \
   TRSM_OCR_MODEL=qwen3.5:9b TRSM_LLM_MODEL=qwen3.5:9b \
   TRSM_LLM_THINK=false TRSM_OLLAMA_TIMEOUT=300 \
   uv run python demo_server.py
   ```
5. Mobil uygulamadan sahte bir sayfa çek, OCR süresini ölç (Oracle: ~8–10 dk).

Tünel çalışmazsa olası nedenler: (a) giriş node'undan GPU node'una port erişimi engelli (kümelerde bazen kapalı), (b) node adı yanlış, (c) iş bitti/sırada. Engelliyse destekten "çalışan işe tünel/port yönlendirme izni var mı" diye sor. Alternatif: Ollama'yı kullanmak yerine toplu işlerde çalışmak (aşağıda).

## Aşama 6 — Ölçüm ve karar

Deneme defteri (her satıra sonucu yaz):

| Soru | Sonuç |
|---|---|
| GPU modeli ve belleği | |
| Kuyrukta bekleme süresi | |
| En uzun iş süresi (`sinfo %l`) | |
| İnternet: giriş / GPU node'u | |
| 9B token hızı (`eval rate`) | |
| Soğuk açılış (modelin belleğe yüklenmesi) | |
| Bir OCR sayfası uçtan uca | |
| Tünel çalıştı mı | |

Karar ağacı:
- **Tünel çalışıyor ve kuyruk beklemesi kısa:** İş başlatılınca (örn. sunum/demo saatinde) 2–8 saatlik rezervasyon yapıp canlı kullanılabilir. Ama sürekli 7/24 değil.
- **Tünel yok ya da kuyruk uzun:** TRUBA'yı **toplu işler** için kullan: örneğin çok sayıda sayfanın OCR'ı ya da Qwen semptom etiketlemesi. Sahte veride betik yaz, sonuçları dosya olarak geri al. Canlı demo Oracle'da (yavaş) ya da seninle kalır.
- **İnternet yok + her şey zor:** Hızı tek sayıyla (token/sn) hocaya raporla, mimari kararı birlikte ver.

## Sık hatalar ve ne yapmalı

| Belirti | Olası neden | Çözüm |
|---|---|---|
| `Invalid account or account/partition combination` | `-A` ya da `-p` yanlış | Hocadan hesap adını teyit et, `sacctmgr show assoc` |
| `Too few CPUs requested` | GPU başına CPU eksik | Kuyruk kuralına göre `--cpus-per-task` artır |
| İş `PD` (pending) kalıyor | Kuyruk dolu | `squeue -u $USER -o "%i %T %r"` ile nedene bak, bekle ya da başka kuyruk dene |
| `CUDA out of memory` | GPU belleği yetersiz | Daha küçük model (`qwen3.5:4b`) ya da daha büyük GPU |
| `connection refused` (tünel) | İş bitti ya da node adı yanlış | `squeue`, yeni `NODE` adı |
| Kota doldu | Model ev dizinine sığmadı | `OLLAMA_MODELS` için scratch/geniş dizin |
| İş birden kapandı | Süre doldu | `--time` değerini artır, tekrar gönder |

## İş bitince temizlik

```bash
squeue -u $USER           # çalışan iş kaldı mı
scancel -u $USER          # hepsini iptal et (GPU'yu boş tutma!)
```
Model dosyaları ve çıktılar sahte veri olsa da işin bitince gereksiz olanları sil. Ortak kaynak, kotaya saygı.

## Hocaya / desteğe sorulacaklar (kısa liste)

1. Hangi hesap adı ve hangi kuyruklara yetkiliyim? Bir işte en fazla kaç GPU, kaç saat?
2. GPU node'ları internete çıkabiliyor mu? Modeli nasıl getirmeliyim?
3. Ollama (ya da vLLM) çalıştırmak ve GPU node'una SSH tüneli açmak serbest mi?
4. Apptainer var mı? Hangi modülle?
5. Kişisel veri içeren çalışmalar için politika nedir? (Şu an yalnız sahte veri kullanıyoruz.)

---

## Gerçek deneme sonuçları (25.11.2026)

- **İlk GPU işi çalıştı** (`debug` kuyruğu, iş 7060140). Kuyrukta yaklaşık birkaç dakika bekledi, `akya3` sunucusunda çalıştı.
- **GPU:** sunucuda 4×**Tesla V100-SXM2-16GB**, sürücü 565.57.01, CUDA 12.7.
- **İnternet:** GPU node'unda `ollama.com` ve `huggingface.co` ikisi de `HTTP/2 200`. **Yani node'dan model indirilebilir** (Yol A).
- **Dikkat:** `--gres=gpu:1` istememize rağmen `nvidia-smi` sunucudaki 4 GPU'yu da gösterdi. Başka kullanıcıların işleri GPU 0 ve 1'i kullanıyordu (GPU 0'da 11 GB dolu). Biz yalnız Slurm'un bize verdiği GPU'yu kullanmalıyız (`CUDA_VISIBLE_DEVICES`). Betiklerde bu değişkeni yazdırıp kontrol et.
- `sbatch` yalnız `/arf/scratch/...` altından gönderilebiliyor.

### Ollama + qwen3.5:9b ilk hız testi (25.11.2026, akya3, tek V100 16 GB)
- Ollama 0.40.18, `/arf/scratch/$USER/ollama` altına `ollama-linux-amd64.tar.zst` ile kuruldu (`.tgz` adresi artık 404; `zstd` giriş node'unda var, GPU node'unda yok gibi görünüyor, bu yüzden giriş node'unda açıldı).
- Slurm'un verdiği GPU: `CUDA_VISIBLE_DEVICES=2` (boştu).
- Üretim hızı: **51,2 token/sn** (ilk istek, model yükleme 10,6 sn dahil) ve **64,5 token/sn** (model sıcakken). Oracle CPU: ~2,9 token/sn. Yaklaşık **22 kat hızlı**.
- Model Türkçe anlamlı cevap verdi. Görüntü (OCR) hızı henüz ölçülmedi.
