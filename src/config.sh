# ---------------------------------------------------------------------------
# KONFIGURASI
# Semua nilai bisa diganti lewat environment:
#   sudo env NAMA=nilai sh setup.sh
# Semua akar artefak berat di /opt (SSD) kecuali kamu ubah.
# ---------------------------------------------------------------------------
GH0ST_ROOT="${GH0ST_ROOT:-/opt/gh0st-pi}"
LLAMA_HOME="${LLAMA_HOME:-$GH0ST_ROOT/llama}"
LLAMA_MODELS="${LLAMA_MODELS:-$GH0ST_ROOT/models}"
UV_HOME="${UV_HOME:-$GH0ST_ROOT/uv}"

HEX_DIR="${HEX_DIR:-$GH0ST_ROOT/tools/hexstrike-ai}"
HEX_ENV="${HEX_ENV:-$HEX_DIR/hexstrike-env}"
HEX_CACHE="${HEX_CACHE:-$GH0ST_ROOT/.cache/pip}"
HEX_PORT="${HEX_PORT:-8888}"
ROUTER_PORT="${GH0ST_ROUTER_PORT:-8090}"     # endpoint OpenAI-compatible Task Router (localhost)

WORKSPACE="${WORKSPACE:-$GH0ST_ROOT/workspace}"
# Runtime Python (config, integrations, skills) dipasang di luar repo.
APP_DIR="${APP_DIR:-$GH0ST_ROOT/app}"

SV="${SV:-/etc/sv/llama}"
SV_ROUTER="${SV_ROUTER:-/etc/sv/gh0st-router}"
RN="${RN:-/etc/runit/runsvdir/default}"
SVLOG_DIR="${SVLOG_DIR:-/var/log/llama}"
ROUTER_LOG_DIR="${ROUTER_LOG_DIR:-/var/log/gh0st-router}"
BIN_DIR="${BIN_DIR:-/usr/local/bin}"

# User sistem khusus utk service llama (tanpa hak root, tanpa login)
LLAMA_USER="${LLAMA_USER:-_llama}"
LLAMA_STATE="${LLAMA_STATE:-/var/lib/llama}"

STATE_FILE="$GH0ST_ROOT/.gh0st-pi-state"

PORT="${GH0ST_PORT:-8080}"
# CTX: 16384 cocok utk Qwen3-4B (default, RAM ~3 GB). Utk 7B/8B/9B yang
# jalan bersamaan dgn HexStrike/Pi di 16 GB, turunkan lewat env:
#   sudo env GH0ST_CTX=8192 sh setup.sh
CTX="${GH0ST_CTX:-16384}"
THREADS="${GH0ST_THREADS:-}"          # kosong = otomatis (jumlah core - 2)
THINK_EXPLICIT="${GH0ST_THINKING:+1}"   # 1 jika kamu memberi nilai eksplisit
GH0ST_THINKING="${GH0ST_THINKING:-off}" # off = jawaban cepat (disarankan di CPU); on = mode "berpikir"
GH0ST_AUTOSTART="${GH0ST_AUTOSTART:-0}" # 0 = AI TIDAK nyala otomatis saat boot (hemat RAM 16GB)
READY_TIMEOUT="${GH0ST_READY_TIMEOUT:-180}"

GH0ST_BACKEND="${GH0ST_BACKEND:-cpu}"
case "${GH0ST_NGPU:-}" in
  "")
    case "$GH0ST_BACKEND" in
      cpu|auto) NGPU=0 ;;
      *)        NGPU=99 ;;
    esac
    ;;
  *) NGPU="$GH0ST_NGPU" ;;
esac

# FORCE_BUILD lama tetap dikenali sbg alias
GH0ST_REINSTALL="${GH0ST_REINSTALL:-${FORCE_BUILD:-0}}"
GH0ST_SKIP_INSTALL="${GH0ST_SKIP_INSTALL:-0}"
GH0ST_INSTALL_UV="${GH0ST_INSTALL_UV:-0}"
GH0ST_INSTALL_PI="${GH0ST_INSTALL_PI:-1}"
GH0ST_INSTALL_HEXSTRIKE="${GH0ST_INSTALL_HEXSTRIKE:-1}"
GH0ST_INSTALL_BROWSER="${GH0ST_INSTALL_BROWSER:-1}"  # 0 = lewati paket firefox/geckodriver
GH0ST_SYNC_PI_MCP="${GH0ST_SYNC_PI_MCP:-1}"         # 0 = jangan sinkronkan MCP ke Pi saat setup
GH0ST_SYNC_PI_ROUTING="${GH0ST_SYNC_PI_ROUTING:-1}" # 0 = jangan daftarkan gh0st-router di Pi

# Sumber unduhan (bisa di-override, mis. utk mirror / tes)
LLAMA_INSTALLER_URL="${LLAMA_INSTALLER_URL:-https://llama.app/install.sh}"
UV_INSTALLER_URL="${UV_INSTALLER_URL:-https://astral.sh/uv/install.sh}"
HF_BASE="${HF_BASE:-https://huggingface.co}"

# HexStrike: dikunci ke commit tertentu (HEAD per 2026-08-03). Kosongkan HEX_REF = ikut HEAD (TIDAK disarankan).
REPO_HEX="${REPO_HEX:-https://github.com/0x4m4/hexstrike-ai.git}"
HEX_REF="${HEX_REF:-d689933ff579d839c676c82b231f8e98326c5f04}"

# Pi (agent coding). Versi dikunci; dipilih yang sudah >14 hari beredar & tanpa install-script.
# Pi >= 1.5 punya MCP bawaan (`pi mcp`), jadi versi dikunci minimal 1.5.2.
PI_PKG="${PI_PKG:-@earendil-works/pi-coding-agent}"
PI_VERSION="${PI_VERSION:-1.5.2}"
PI_EXT_LIST="${PI_EXT_LIST:-pi-llama-cpp@0.17.0 pi-web-access@0.48.0}"
# Pi >= 1.5 sudah punya dukungan MCP bawaan (pi mcp), jadi pi-mcp-adapter
# tidak dipasang default agar tidak ada dua lapisan MCP. Bisa ditambah lewat
# GH0ST_PI_EXT_EXTRA bila memang dibutuhkan.
# Ekstensi tambahan = OPT-IN (belum diaudit kodenya). Contoh:
#   GH0ST_PI_EXT_EXTRA="pi-agent-modes@0.3.0 pi-manage-todo-list@0.4.0"
PI_EXT_EXTRA="${GH0ST_PI_EXT_EXTRA:-}"

# ---------------------------------------------------------------------------
# MODEL GGUF LOKAL (repo|filename). Urutan = urutan unduh; entri pertama
# adalah model default. Kebijakan hybrid: LOKAL = tulang punggung.
#
#   Qwen3-4B             agent loop, recon, quick script   (default, tercepat)
#   Qwen3-8B             deep analysis lokal saat offline
#   Qwen2.5-Coder-7B     hard coding (C/Zig/Python/Bash), PoC, RE script
#   Qwen2.5-Coder-3B     autocomplete, fallback RAM sempit
#   GLM-4-9B abliterated exploit dev sensitif/uncensored  (MANUAL ONLY;
#                        pakai dgn GH0ST_CTX=8192; bukan daily driver)
#
# Verifikasi repo/filename varian *abliterated* sebelum setup — nama repo
# bisa berbeda antar maintainer. Jika ragu, cek dulu di HF sebelum unduh.
#
# DeepSeek-R1-0528-Qwen3-8B (OPT-IN, TIDAK di daftar default):
#   - Selalu menghasilkan <think> panjang -> ~2-3 tok/s di CPU.
#   - Hanya utk one-shot offline deep reasoning, bukan tool-calling.
#   - Tambahkan lewat env override, contoh:
#       sudo env MODELS_LIST='unsloth/Qwen3-4B-GGUF|Qwen3-4B-Q4_K_M.gguf
#       unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF|DeepSeek-R1-0528-Qwen3-8B-Q4_K_M.gguf' sh setup.sh
# ---------------------------------------------------------------------------
if [ -z "${MODELS_LIST:-}" ]; then
  if [ "${GH0ST_DOWNLOAD_ALL_MODELS:-0}" = 1 ]; then
    MODELS_LIST='unsloth/Qwen3-4B-GGUF|Qwen3-4B-Q4_K_M.gguf
unsloth/Qwen3-8B-GGUF|Qwen3-8B-Q4_K_M.gguf
unsloth/Qwen2.5-Coder-7B-Instruct-GGUF|Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf
unsloth/Qwen2.5-Coder-3B-Instruct-GGUF|Qwen2.5-Coder-3B-Instruct-Q4_K_M.gguf
bartowski/glm-4-9b-chat-abliterated-GGUF|glm-4-9b-chat-abliterated-Q4_K_M.gguf
mradermacher/Ministral-3-8B-Instruct-2512-BF16-abliterated-GGUF|Ministral-3-8B-Instruct-2512-BF16-abliterated.Q4_K_M.gguf'
  else
    # Default: hanya model default (~2.5 GB). Model lain diunduh saat diminta:
    #   sudo env GH0ST_DOWNLOAD_ALL_MODELS=1 sh setup.sh
    #   sudo env MODELS_LIST='unsloth/Qwen3-8B-GGUF|Qwen3-8B-Q4_K_M.gguf' sh setup.sh
    MODELS_LIST='unsloth/Qwen3-4B-GGUF|Qwen3-4B-Q4_K_M.gguf'
  fi
fi

DEFAULT_MODEL_FILE="${GH0ST_DEFAULT_MODEL:-Qwen3-4B-Q4_K_M.gguf}"

# Status; diisi saat runtime
HEX_OK=0
LLAMA_SMOKE="belum dites"
PI_STATUS="dilewati"
PI_FAIL=""
PI_EXT_INSTALLED=""
ROUTER_SMOKE="belum dites"
LLAMA_BIN=""
LLAMA_HELP=""
LLAMA_VER=""
UV_BIN=""
FAILED=""
DEFAULT_MODEL=""
