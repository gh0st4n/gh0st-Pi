# Komponen

## Installer (`setup.sh`, `src/`)

Modul POSIX Shell:

| Modul | Fungsi |
|---|---|
| `common.sh` | helper, fetch terverifikasi, `run_as` (tanpa root), cek versi Node |
| `config.sh` | nilai default dan override lewat environment |
| `preflight.sh` | cek root, xbps, runit, `chpst`, `useradd`, `sha256sum`, validasi config |
| `gpu.sh` | deteksi GPU via sysfs/lspci, rekomendasi backend |
| `deps.sh` | paket xbps inti, Node, PyYAML, Firefox/GeckoDriver |
| `llama.sh` | pasang llama dari installer resmi sebagai `_llama`, salin binari ke root |
| `models.sh` | unduh GGUF (resume, verifikasi header + SHA256 HF) |
| `env.sh` | blok env shell user (`LLAMA_MODELS`, `LLAMA_SERVER_URL`, `PI_TELEMETRY=0`) |
| `uv.sh` | opsional (`GH0ST_INSTALL_UV=1`), default off |
| `service.sh` | service runit `llama` (`/etc/sv/llama`) dan `gh0st-router` (`/etc/sv/gh0st-router`), bind `127.0.0.1` |
| `pi.sh` | pasang Pi dan ekstensi sebagai user biasa |
| `hexstrike.sh` | pasang `hexstrike-ai/` lokal atau clone upstream, venv, peluncur aman |
| `helpers.sh` | runtime `$GH0ST_ROOT/app`, CLI `gh0st-ai`, skill Pi, sinkron MCP dan provider router Pi |
| `finalize.sh` | hak akses, state file, ringkasan |

Mode one-line di `setup.sh` mengunduh arsip repository ke direktori sementara,
memvalidasi checksum (bila `GH0ST_TARBALL_SHA256` diisi), lalu menjalankan
`setup.sh` yang sama. Tidak ada business logic kedua.

## Shared Task Router (`integrations/routing/`)

- `config.py`: memuat dan memvalidasi `config/routing/routing.yaml` dan
  `config/ai/models.yaml`. Menolak `fallback.policy` selain `same-tier`.
- `router.py`: `TaskRouter` dengan metode `classify`, `choose_plan`, `explain`,
  `status`, `complete`. Meneruskan field OpenAI-compatible (`tools`, dll) dan
  menangani respons tool call.
- `server.py`: endpoint HTTP OpenAI-compatible lokal (`/health`,
  `/v1/models`, `/v1/chat/completions`, dukung SSE) untuk Pi dan klien lain;
  virtual model `gh0st-auto`, `gh0st-local`, `gh0st-cloud`.
- `integrations/pi_integration.py`: menulis/menghapus provider `gh0st-router`
  di `~/.pi/agent/models.json` dan default di `settings.json` Pi.
- Service runit `gh0st-router` menjalankan server ini di `127.0.0.1:8090`.
- Kategori task: `general_chat`, `hard_coding`, `soft_coding`, `code_review`,
  `debugging`, `reverse_engineering`, `vulnerability_research`, `web_security`,
  `api_security`, `reconnaissance`, `browser_automation`,
  `long_context_analysis`.
- Log pemakaian JSONL di `$GH0ST_ROOT/state/router-usage.jsonl` (tanpa isi
  pesan dan tanpa secret).

## MCP Controller (`integrations/mcp/`)

- `registry.py`: membaca `config/mcp/servers.yaml`, memperluas placeholder
  path dari state installer, menyimpan override enable/disable di
  `~/.config/gh0st-pi/mcp-state.json`.
- `controller.py`: `list`, `status`, `enable`, `disable`, `start`, `stop`,
  `restart`, `logs`, `test`, `sync_pi`.
- Sinkronisasi Pi memakai `pi mcp add/remove` dan hanya menyentuh nama server
  yang dikelola gh0st-Pi (`managed`). Pi >= 1.5 punya MCP bawaan; ekstensi
  `pi-mcp-adapter` tidak dipasang default.

## CLI (`bin/gh0st-ai`, `integrations/cli/`)

- `bin/gh0st-ai` menangani layanan llama (`start`, `stop`, `restart`,
  `service`, `model`, `think`, `test`, `url`, `logs`).
- `integrations/cli/main.py` menangani `status`, `doctor`, `config`,
  `routing`, `provider`, `mcp`, `skills`, `browser`.
- `integrations/diagnostics.py` berisi helper read-only untuk memeriksa llama,
  HexStrike, browser, dan Pi; handler CLI tidak menaruh logika tersebut.
- Exit code: 0 sukses, 1 error, 2 argumen salah.

## HexStrike AI (`hexstrike-ai/`)

Platform modular dengan `agents/`, `api/`, `config/`, `core/`, `integrations/`,
`mcp_layer/`, `modules/`, `services/`, `tests/`.

- Agent: recon, web security, API security, browser, bug bounty, reverse
  engineering, exploit research, vulnerability, report.
- Browser Automation adalah satu modul bersama (`modules/browser_automation/`)
  yang dipakai agent melalui `BaseAgent`/module registry.
- API modular (`api/app.py` dengan `create_app`) dijalankan oleh peluncur
  `bin/hexstrike_local.py` yang memaksa bind `127.0.0.1` dan debug off.
- MCP server modular (`hexstrike_mcp_modular.py`) adalah klien tipis ke API.

## Skills (`skills/`)

Skill berbasis `SKILL.md` (frontmatter `name`, `description`), dipasang ke
`~/.pi/agent/skills/gh0st-pi/`:

- `hard-coding-systems`
- `soft-coding-automation`
- `code-review-security`
- `reverse-engineering`
- `web-security`
- `bug-bounty-reporter`

`integrations/skills.py` memvalidasi metadata (batas yang sama dengan loader Pi),
mengukur ukuran/estimasi token, dan mencocokkan skill lokal dengan tugas lewat
`gh0st-ai skills list|match|show|check`. Tidak ada pemasangan skill eksternal
otomatis; evaluasi optimasi ada di `docs/configuration/optimizations.md`.
