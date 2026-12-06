#!/bin/bash
# TRUBA: Ollama servis işi (yalnız sahte veri). /arf/scratch/$USER/trsm_deneme altından gönderilir:
#   sed -i 's/KULLANICI_ADI/'"$USER"'/' ollama_servis.sh && sbatch ollama_servis.sh
#SBATCH -A KULLANICI_ADI
#SBATCH -p akya-cuda
#SBATCH --gres=gpu:1
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --cpus-per-task=10
#SBATCH --time=02:00:00
#SBATCH -J ollama_servis
#SBATCH -o ollama_servis_%j.out
#SBATCH -e ollama_servis_%j.err

BASE=/arf/scratch/$USER
export OLLAMA_MODELS=$BASE/ollama/models
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_CONTEXT_LENGTH=8192
export OLLAMA_KEEP_ALIVE=-1

echo "NODE: $(hostname)"
echo "GPU: $CUDA_VISIBLE_DEVICES"

$BASE/ollama/bin/ollama serve &
SERVE_PID=$!

# Sunucu ayağa kalkana kadar bekle (en çok 60 sn)
for i in $(seq 1 60); do
  curl -s http://127.0.0.1:11434/api/tags >/dev/null && break
  sleep 1
done

# Modeli belleğe ön yükle
curl -s http://127.0.0.1:11434/api/generate \
  -d '{"model":"qwen3.5:9b","prompt":"merhaba","stream":false,"think":false,"options":{"num_predict":1}}' >/dev/null
echo "HAZIR: $(date)"

wait $SERVE_PID
