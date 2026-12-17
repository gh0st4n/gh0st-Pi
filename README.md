# gh0st-Pi

Ekosistem AI Agent modular lokal untuk T4n OS / Void Linux (glibc), dengan
Pi Coding Agent sebagai antarmuka utama. Ringan, local-first, dan dapat
berjalan tanpa layanan cloud.

## Status pengembangan

- gh0st-Pi saat ini sedang dibangun ulang menggunakan
  `Freebuff-Deepseek V4.1 Flash Fast | High`.
- Pengembangan proyek ini akan dilanjutkan pada pertengahan tahun 2027.

Komponen utama:

- **llama.cpp** sebagai engine inferensi lokal (service runit, user `_llama`,
  bind `127.0.0.1`).
- **Pi Coding Agent** + `pi-llama-cpp` + `pi-web-access`, MCP bawaan Pi, dan
  skill `SKILL.md`. Pi memakai shared Task Router lewat service lokal
  `gh0st-router` (`127.0.0.1:8090/v1`); jalur direct-local tetap tersedia.
- **Shared Task Router** (`integrations/routing/`) dengan priority local dan
  fallback same-tier; endpoint OpenAI-compatible lokal; OmniRoute opsional
  sebagai gateway.
- **HexStrike AI** modular (`hexstrike-ai/`) dengan agent, browser automation
  (Selenium + Firefox + GeckoDriver), API `127.0.0.1`, dan MCP.
- **MCP Controller** terpusat (`gh0st-ai mcp ...`) dengan lazy loading dan
  sinkronisasi ke Pi.
- **Installer one-line** (`setup.sh`) dan uninstaller modular.

## Mulai cepat

```sh
# One-line (tanpa git clone)
curl -fsSL https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh | sh

# Atau dari repo
sudo sh setup.sh
```

Catatan: jalankan one-line sebagai user biasa (`| sh`, bukan `| sudo bash`).
Installer memakai `sudo`/`doas` hanya untuk tahap yang membutuhkan root.

Opsi versi:

```sh
curl -fsSL https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh \
  | sh -s -- --ref v1.0.0
```

Setelah instalasi:

```sh
gh0st-ai start                  # nyalakan llama lokal
gh0st-ai doctor                 # cek kesehatan
gh0st-ai status
gh0st-ai routing explain "tulis kode C dengan sanitizer"
gh0st-ai mcp start hexstrike    # opsional: API HexStrike
pi                              # model lokal, MCP, dan skills
gh0st-ai stop                   # bebaskan RAM
```

Default setup hanya mengunduh model Qwen3-4B (~2.5 GB). Semua kandidat model
tercatat di `config/ai/models.yaml`; unduh yang lain saat dibutuhkan:

```sh
sudo env MODELS_LIST='unsloth/Qwen3-8B-GGUF|Qwen3-8B-Q4_K_M.gguf' sh setup.sh
```

## Prinsip keamanan

- Service llama berjalan sebagai user sistem `_llama`; binari milik root.
- HexStrike API selalu bind `127.0.0.1` lewat peluncur `gh0st-hexstrike` /
  `hexstrike_local.py` (debug off).
- Secret tidak disimpan installer; provider membaca API key dari environment
  dan log di-redact.
- Routing tidak pernah berpindah tier secara diam-diam. Mode `local-only`
  tersedia lewat config atau `--local-only`.
- Scope dan approval HexStrike tetap ditegakkan untuk semua aksi pengujian.
- Hanya MCP yang di-enable yang disinkronkan ke Pi; tidak ada server yang
  menyala otomatis saat boot.

## Dokumentasi

Dokumentasi proyek utama ada di `docs/`:

- Arsitektur: [overview](docs/architecture/overview.md),
  [components](docs/architecture/components.md),
  [data-flow](docs/architecture/data-flow.md)
- Instalasi: [requirements](docs/installation/requirements.md),
  [installation](docs/installation/installation.md)
- Konfigurasi: [models](docs/configuration/models.md),
  [providers](docs/configuration/providers.md),
  [routing](docs/configuration/routing.md),
  [mcp](docs/configuration/mcp.md),
  [skills](docs/configuration/skills.md),
  [optimizations](docs/configuration/optimizations.md)
- Integrasi: [pi](docs/integrations/pi.md),
  [hexstrike](docs/integrations/hexstrike.md),
  [browser](docs/integrations/browser.md),
  [omniroute](docs/integrations/omniroute.md)
- Development: [structure](docs/development/structure.md),
  [contributing](docs/development/contributing.md),
  [coding-standards](docs/development/coding-standards.md)
- Testing: [testing](docs/testing/testing.md)
- Troubleshooting:
  [common-issues](docs/troubleshooting/common-issues.md)

## Testing

```sh
# Test proyek utama (butuh PyYAML)
python3 -m unittest discover -s tests -t .

# Test subsistem HexStrike
cd hexstrike-ai && .venv/bin/python -m pytest
```

## Status

Bagian yang sudah diverifikasi di lingkungan pengembangan (T4n OS):

- Unit/integration test proyek utama (routing, config, MCP, Pi, skills,
  installer, dokumentasi).
- Seluruh test subsistem HexStrike yang tidak membutuhkan tool eksternal
  (5 test live browser di-skip karena GeckoDriver tidak terpasang).
- Peluncur HexStrike memuat layout modular (`api/app.py`) dan bind
  `127.0.0.1`.
- Loader Pi 1.5.2 membaca 6 skill tanpa diagnostic; `gh0st-ai skills check`
  bersih.
- `setup.sh gpu-check`, `setup.sh --help`, dan `uninstall.sh --dry-run`
  terisolasi (namespace root sementara) berjalan.

Belum diuji end-to-end: instalasi penuh `setup.sh`, unduhan model nyata,
service runit aktif, browser nyata dengan GeckoDriver, koneksi OmniRoute, dan
sesi Pi dengan model lokal. Lihat `docs/testing/testing.md` untuk rincian dan
[`docs/testing/verification.md`](docs/testing/verification.md) untuk daftar
item yang belum diverifikasi beserta langkah verifikasinya.

## Kredit dan lisensi

Berdiri di atas: T4n OS, Void Linux, runit, XBPS, llama.cpp, installer
llama.app, Pi coding agent, pi-llama-cpp, pi-web-access, HexStrike AI, Astral
uv, Hugging Face, Unsloth GGUF, Bartowski GGUF, serta maintainer paket dan
tool keamanan yang dipakai secara terpisah.

Lisensi: lihat [LICENSE](LICENSE).
