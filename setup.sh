#!/bin/sh
set -e

# ---------------------------------------------------------------------------
# gh0st-Pi installer (manual dan one-line).
#
# Manual:
#   sudo sh setup.sh
#
# One-line (tanpa git clone):
#   curl -fsSL https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh | sh
#   wget -qO-  https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh | sh
#
# Opsi versi: --ref <branch|tag>  atau  GH0ST_REF=<branch|tag>
# Integritas: GH0ST_TARBALL_SHA256=<sha256> (opsional, sangat disarankan untuk rilis)
# ---------------------------------------------------------------------------

GH0ST_REPO_SLUG="${GH0ST_REPO_SLUG:-gh0st4n/gh0st-Pi}"
GH0ST_REF="${GH0ST_REF:-main}"
GH0ST_REQUIRED_MODULES="common config preflight gpu deps llama models env uv service helpers pi hexstrike finalize"

setup_usage() {
  cat <<'EOF'
Usage: sudo sh setup.sh [--ref <branch|tag>]
       sh setup.sh gpu-check     (laporan GPU, tanpa root)
       sh setup.sh --help

Env utama: GH0ST_ROOT, GH0ST_BACKEND, GH0ST_CTX, GH0ST_PORT, HEX_PORT,
GH0ST_ROUTER_PORT, MODELS_LIST, GH0ST_DOWNLOAD_ALL_MODELS,
GH0ST_INSTALL_BROWSER, GH0ST_INSTALL_PI, GH0ST_INSTALL_HEXSTRIKE,
GH0ST_SYNC_PI_MCP, GH0ST_SYNC_PI_ROUTING, GH0ST_TARBALL_SHA256.
Lihat docs/installation/installation.md untuk detail.
EOF
}

if [ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ]; then
  setup_usage
  exit 0
fi

if [ "${1:-}" = "--ref" ]; then
  if [ -z "${2:-}" ]; then
    printf '%s: --ref butuh nilai (contoh: --ref main atau --ref v1.0.0)\n' "$0" >&2
    exit 2
  fi
  GH0ST_REF="$2"
  shift 2
fi

SELF_DIR=""
case "$0" in
  */*)
    SELF_DIR=$(CDPATH='' cd -- "$(dirname "$0")" 2>/dev/null && pwd) || SELF_DIR=""
    ;;
  *)
    # Dijalankan lokal sebagai 'sh setup.sh' ($0 tanpa slash). Saat one-line
    # 'curl ... | sh', $0 adalah 'sh'/'bash' dan file itu tidak ada di cwd.
    if [ -f "$0" ]; then
      SELF_DIR=$(CDPATH='' cd -- "$(dirname "$0")" 2>/dev/null && pwd) || SELF_DIR=""
    fi
    ;;
esac

# ---------------------------------------------------------------------------
# Bootstrap one-line: jika src/ tidak ada di samping setup.sh, unduh seluruh
# repository ke direktori sementara lalu jalankan setup.sh dari sana.
# Bisnis logic instalasi TIDAK diduplikasi di sini.
# ---------------------------------------------------------------------------
if [ -z "$SELF_DIR" ] || [ ! -f "$SELF_DIR/src/common.sh" ]; then
  BOOT_TMP=""
  cleanup_bootstrap() {
    if [ -n "${BOOT_TMP:-}" ] && [ -d "$BOOT_TMP" ]; then
      rm -rf "$BOOT_TMP"
    fi
  }
  trap cleanup_bootstrap 0 HUP INT TERM

  boot_err() {
    printf 'setup.sh (bootstrap): %s\n' "$*" >&2
    exit 1
  }

  BOOT_TMP=$(mktemp -d "${TMPDIR:-/tmp}/gh0st-pi.XXXXXX") || boot_err "gagal membuat direktori sementara"
  ARCHIVE="$BOOT_TMP/repo.tar.gz"

  if [ -n "${GH0ST_SOURCE_URL:-}" ]; then
    URL="$GH0ST_SOURCE_URL"
  else
    if [ -n "${GH0ST_REF_KIND:-}" ]; then
      REF_KIND="$GH0ST_REF_KIND"
    else
      case "$GH0ST_REF" in
        main|master) REF_KIND="heads" ;;
        v[0-9]*)     REF_KIND="tags" ;;
        *)           REF_KIND="heads" ;;
      esac
    fi
    URL="${GH0ST_ARCHIVE_BASE:-https://github.com/${GH0ST_REPO_SLUG}/archive/refs}/${REF_KIND}/${GH0ST_REF}.tar.gz"
  fi

  printf 'setup.sh: mengunduh sumber %s\n' "$URL" >&2

  download_ok=0
  if command -v curl >/dev/null 2>&1; then
    if curl -fsSL --connect-timeout 20 --retry 2 -o "$ARCHIVE" "$URL"; then
      download_ok=1
    fi
  elif command -v wget >/dev/null 2>&1; then
    if wget -q --tries=2 --timeout=20 -O "$ARCHIVE" "$URL"; then
      download_ok=1
    fi
  else
    boot_err "curl dan wget tidak ditemukan; pasang salah satunya lalu ulangi"
  fi

  if [ "$download_ok" != 1 ] || [ ! -s "$ARCHIVE" ]; then
    boot_err "gagal mengunduh repository dari $URL (cek koneksi dan nama ref)"
  fi

  got_sha=$(sha256sum "$ARCHIVE" 2>/dev/null | cut -d' ' -f1 || true)
  if [ -n "${GH0ST_TARBALL_SHA256:-}" ]; then
    if [ "$got_sha" != "$GH0ST_TARBALL_SHA256" ]; then
      boot_err "SHA256 tidak cocok (didapat: ${got_sha:-?}); file tidak dieksekusi"
    fi
    printf 'setup.sh: checksum SHA256 cocok (%s)\n' "$got_sha" >&2
  else
    printf 'setup.sh: catatan tanpa checksum pin; sha256 arsip = %s\n' "${got_sha:-?}" >&2
  fi

  tar -xzf "$ARCHIVE" -C "$BOOT_TMP" >/dev/null 2>&1 || boot_err "arsip tidak bisa diekstrak (rush/tidak valid)"
  rm -f "$ARCHIVE"

  BOOT_ROOT=""
  for candidate in "$BOOT_TMP"/*; do
    if [ -d "$candidate" ] && [ -f "$candidate/setup.sh" ] && [ -d "$candidate/src" ]; then
      BOOT_ROOT="$candidate"
      break
    fi
  done
  [ -n "$BOOT_ROOT" ] || boot_err "setup.sh tidak ditemukan di dalam arsip repository"

  for _module in $GH0ST_REQUIRED_MODULES; do
    [ -f "$BOOT_ROOT/src/${_module}.sh" ] || boot_err "modul wajib hilang di arsip: src/${_module}.sh"
  done
  [ -f "$BOOT_ROOT/config/routing/routing.yaml" ] || boot_err "config/routing/routing.yaml hilang di arsip"

  if [ "$(id -u)" -ne 0 ]; then
    PRIV=""
    if command -v sudo >/dev/null 2>&1; then
      PRIV="sudo"
    elif command -v doas >/dev/null 2>&1; then
      PRIV="doas"
    else
      boot_err "instalasi butuh akses root, tetapi sudo/doas tidak ditemukan"
    fi
    printf 'setup.sh: meminta akses root untuk tahap instalasi (unduhan tetap sebagai user biasa)\n' >&2
    set +e
    "$PRIV" env GH0ST_REF="$GH0ST_REF" sh "$BOOT_ROOT/setup.sh" "$@"
    rc=$?
    set -e
    exit "$rc"
  fi

  set +e
  env GH0ST_REF="$GH0ST_REF" sh "$BOOT_ROOT/setup.sh" "$@"
  rc=$?
  set -e
  exit "$rc"
fi

SCRIPT_DIR="$SELF_DIR"
SRC_DIR="$SCRIPT_DIR/src"

if [ ! -d "$SRC_DIR" ]; then
  printf '%s: direktori src/ tidak ditemukan: %s\n' "$0" "$SRC_DIR" >&2
  exit 1
fi

for _module in $GH0ST_REQUIRED_MODULES; do
  _file="$SRC_DIR/${_module}.sh"
  if [ ! -f "$_file" ]; then
    printf '%s: modul wajib hilang: %s\n' "$0" "$_file" >&2
    exit 1
  fi
  . "$_file"
done

main() {
  case "${1:-}" in
    ""|gpu-check) ;;
    --help|-h) setup_usage; exit 0 ;;
    *) printf '%s: Opsi tidak dikenal: %s (lihat --help)\n' "$0" "$1" >&2; exit 2 ;;
  esac

  # Mode hanya-cek: tidak menyentuh sistem, tidak butuh root
  if [ "${1:-}" = "gpu-check" ] || [ "${GPU_CHECK_ONLY:-0}" = 1 ]; then
    detect_gpus
    report_gpus
    exit 0
  fi

  require_root_and_xbps
  validate_config

  # sudo -> SUDO_USER ; doas -> DOAS_USER
  REAL_USER="${SUDO_USER:-${DOAS_USER:-${USER:-}}}"
  REAL_HOME=""
  if [ -n "$REAL_USER" ]; then
    REAL_HOME=$(getent passwd "$REAL_USER" 2>/dev/null | cut -d: -f6)
  fi
  if [ -z "$REAL_HOME" ]; then
    warn "Home user biasa tidak ketemu (REAL_USER='${REAL_USER:-}'); langkah per-user (Pi, HexStrike, env shell) dilewati."
  elif [ "$REAL_USER" = root ]; then
    warn "Dijalankan sebagai root langsung. Langkah per-user (Pi, HexStrike, env shell) dilewati; jalankan lewat 'sudo' dari akun biasa."
  fi

  # catat lokasi sejak awal supaya uninstall.sh tahu bahkan bila setup terhenti di tengah
  write_state

  install_deps
  install_browser_deps
  detect_gpus
  report_gpus

  install_official_llama
  download_models
  setup_env
  setup_service

  install_pi
  install_uv
  install_hexstrike
  install_helpers
  setup_router_service
  configure_pi_routing
  configure_pi_mcp

  finalize
}

main "$@"
