# Integrasi Pi Coding Agent

Pi adalah antarmuka utama pengguna gh0st-Pi.

## Instalasi

`src/pi.sh` memasang `@earendil-works/pi-coding-agent` versi terkunci
(`PI_VERSION`, default `1.5.2`) sebagai user biasa ke `~/.local`, lalu membuat
symlink di `$BIN_DIR/pi`. Ekstensi default:

- `pi-llama-cpp@0.17.0` (inferensi lokal langsung ke llama.cpp);
- `pi-web-access@0.48.0` (Web Search & Fetch; dapat dilewati lewat
  `PI_EXT_LIST=pi-llama-cpp@0.17.0`).

Ekstensi tambahan bersifat opt-in lewat `GH0ST_PI_EXT_EXTRA`.

Catatan `pi-mcp-adapter`: Pi >= 1.5 punya dukungan MCP bawaan (`pi mcp`), jadi
ekstensi adapter tidak dipasang default untuk menghindari dua lapisan MCP.
Ekstensi yang berhasil dipasang setup dicatat di state file;
`uninstall.sh --try-pi-uninstall` hanya melepas ekstensi yang tercatat itu.
Bila memakai Pi lama atau butuh fitur adapter, pasang setelah diverifikasi
dengan `GH0ST_PI_EXT_EXTRA='pi-mcp-adapter@7.0.1'`.

## Model lokal

`pi-llama-cpp` memakai server llama lokal di
`http://127.0.0.1:$GH0ST_PORT/v1` (default 8080). Env yang ditulis ke shell rc:

```sh
export LLAMA_MODELS=/opt/gh0st-pi/models
export LLAMA_SERVER_URL=http://127.0.0.1:8080
export PI_TELEMETRY=0
```

Jalankan:

```sh
gh0st-ai start     # nyalakan llama
pi                 # di terminal baru
```

Di Pi, pilih model lewat `/models`. Router gateway memakai transport `direct`
(default) atau `omniroute`; jangan menjalankan keduanya untuk request yang
sama.

## Shared Task Router sebagai provider Pi (default)

Agar Pi memakai kebijakan routing yang sama dengan komponen lain, `setup.sh`
menjalankan service runit `gh0st-router` (`/etc/sv/gh0st-router`) sebagai user
biasa dan mendaftarkan provider `gh0st-router` ke `~/.pi/agent/models.json`.
Endpoint default: `http://127.0.0.1:8090/v1` (`ROUTER_PORT`, bind localhost).

Alur:

```text
Pi -> gh0st-router (OpenAI-compatible /v1) -> shared Task Router
       -> local tier  (llama.cpp / OmniRoute local)
       -> cloud tier  (hanya bila kebijakan mengizinkan)
```

Virtual model yang terlihat di Pi:

- `gh0st-auto` (default): routing otomatis, prioritas lokal, cloud hanya bila
  lokal tidak memenuhi dan diizinkan;
- `gh0st-local`: paksa `local-only`;
- `gh0st-cloud`: pilih tier cloud secara eksplisit (tanpa melewati guard data
  sensitif; tidak ditawarkan bila tier cloud nonaktif).

`settings.json` Pi diisi `defaultProvider: gh0st-router` dan
`defaultModel: gh0st-auto`. Tool calling (`tools`, `tool_choice`, dll) dan
mode streaming diteruskan oleh server router. Model yang tidak dikenal
ditolak dengan pesan jelas.

Perintah manajemen:

```sh
gh0st-ai routing serve                 # jalankan manual di foreground
gh0st-ai routing pi-sync               # daftarkan ulang provider ke Pi
gh0st-ai routing pi-sync --keep-default # jangan ubah default Pi
gh0st-ai routing pi-unsync             # lepas provider gh0st-router saja
gh0st-ai status | gh0st-ai doctor      # cek service router dan konfigurasi Pi
```

Sinkronisasi ini bisa dilewati saat setup dengan `GH0ST_SYNC_PI_ROUTING=0`.
`pi-llama-cpp` tetap terpasang sebagai jalur lokal langsung alternatif: pilih
provider `Llama.cpp (...)` di `/models`. Jangan memakai router dan direct-local
untuk request yang sama.

## MCP

`gh0st-ai mcp sync` menambahkan server enabled (default: `hexstrike`) ke
`~/.pi/agent/mcp.json` melalui `pi mcp add`:

```sh
pi mcp list
gh0st-ai mcp test hexstrike
gh0st-ai mcp start hexstrike     # API HexStrike harus hidup untuk tool MCP
```

Bila perintah `pi` tidak ditemukan, sync melaporkannya dan config lokal tetap
diperbarui.

## Skills

Skill `skills/*/SKILL.md` dipasang ke
`~/.pi/agent/skills/gh0st-pi/` oleh `setup.sh`. Skill dimuat berdasarkan
konteks; daftar: hard-coding-systems, soft-coding-automation,
code-review-security, reverse-engineering, web-security, bug-bounty-reporter.
Untuk memuat manual: `pi --skill skills/web-security`.

Validasi, ukuran, dan pencarian lokal:

```sh
gh0st-ai skills list
gh0st-ai skills check
gh0st-ai skills match "uji XSS dan SSRF pada API"
gh0st-ai skills show web-security
```

Detail format, ukuran (~4.038 token untuk 6 skill, ~519-746 token per skill),
dan evaluasi optimasi (`find-skill`, Ponytail, Caveman, RTK, Headroom,
Codebase Memory MCP, REA, 9Router, OmniRoute) ada di
[`docs/configuration/skills.md`](../configuration/skills.md) dan
[`docs/configuration/optimizations.md`](../configuration/optimizations.md).
Tidak ada skill eksternal yang diunduh atau dipasang otomatis.

## Error yang jelas

- Provider tidak tersedia → `gh0st-ai doctor`, `gh0st-ai provider status`,
  `gh0st-ai status`.
- Router mati → Pi menampilkan error koneksi ke `127.0.0.1:8090`; cek
  `gh0st-ai status`, lalu nyalakan service: `sv up /etc/sv/gh0st-router` atau
  `gh0st-ai routing serve`; log di `/var/log/gh0st-router/current`.
- Router menolak request (local-only/data sensitif/provider tier gagal) → Pi
  menampilkan JSON error `{"error": {...}}` dengan tipe dan pesan yang jelas;
  cek `gh0st-ai routing explain "<task>"`.
- Model belum diunduh → `gh0st-ai start` memberi pesan model tidak ada.
- MCP gagal → `gh0st-ai mcp test hexstrike` dan `gh0st-ai mcp logs hexstrike`.
