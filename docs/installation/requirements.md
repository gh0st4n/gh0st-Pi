# Prasyarat

## Sistem operasi

- T4n OS / Void Linux (glibc) dengan `xbps-install`.
- runit (`sv`, `chpst`, `runsvdir`) dan `useradd` (paket `shadow`).
- `sha256sum` (coreutils), `tar`, `curl` atau `wget`.

## Akun

- Jalankan manual dengan `sudo sh setup.sh` dari akun biasa (bukan login root)
  agar langkah per-user (Pi, HexStrike, env shell, skill, MCP Pi) berjalan.
- One-line installer mengunduh sebagai user biasa dan meminta `sudo`/`doas`
  hanya untuk tahap instalasi.

## Paket yang dipasang installer

Wajib: `git pkg-config curl ca-certificates nodejs python3 python3-yaml
procps-ng`. Opsional/bantuan: `zstd` (disarankan untuk installer llama),
`pciutils` (laporan GPU), `firefox` dan `geckodriver` (Browser Automation;
dapat dilewati dengan `GH0ST_INSTALL_BROWSER=0`).

Jika `geckodriver` tidak tersedia di repo xbps, pasang manual atau atur path-nya
di `hexstrike-ai/config/browser.yaml`.

## Node.js dan Pi

- Node.js >= 22.19 untuk Pi.
- Pi dipasang dengan `npm install -g --prefix ~/.local` sebagai user biasa.
- Pi >= 1.5 menyediakan MCP bawaan (`pi mcp add`). Jika versi Pi lebih tua,
  tambahkan `pi-mcp-adapter` lewat `GH0ST_PI_EXT_EXTRA` setelah diverifikasi.

## Hardware

- RAM 16 GB cukup untuk model 4B/8B.
- Default installer hanya mengunduh model default Qwen3-4B (~2.5 GB). Model
  lain diunduh saat diminta.
- GPU opsional. Default backend `cpu`. Backend lain: `GH0ST_BACKEND=cuda|rocm|vulkan|auto`.

## Jaringan

Internet diperlukan saat setup untuk: paket xbps, installer llama, model
Hugging Face, paket npm Pi/ekstensi, dan (jika tidak ada source lokal)
repository HexStrike upstream.

## Kredensial

Installer tidak menyimpan API key. Provider cloud membaca kunci dari
environment (mis. `OMNIROUTE_API_KEY`, `GH0ST_CLOUD_API_KEY`). Token HexStrike
dibaca dari `HEXSTRIKE_API_TOKEN` dan `HEXSTRIKE_APPROVAL_TOKEN`.
