# Troubleshooting

Mulai dari:

```sh
gh0st-ai doctor
gh0st-ai status
gh0st-ai logs
```

## `PyYAML tidak tersedia`

```sh
sudo xbps-install -S python3-yaml
```

## Model tidak ditemukan saat `gh0st-ai start`

Model aktif belum diunduh. Unduh model default dengan `sudo sh setup.sh`, atau
ganti model: `gh0st-ai model`.

## llama tidak siap / `/v1/models` tidak menjawab

- Cek log: `gh0st-ai logs`.
- Pastikan service tertaut: `ls -l /etc/runit/runsvdir/default/llama`.
- Pastikan user `_llama` dapat membaca file model (model di `/home` yang
  tertutup bisa gagal; taruh di `/opt`).
- Coba nyalakan manual: `gh0st-ai start`.

## `gh0st-ai routing test` gagal di tier lokal

Pesan menyebut provider dan alasan. Router tidak akan pindah ke cloud; ini
sesuai kebijakan same-tier. Periksa:

- `gh0st-ai provider status` (endpoint lokal hidup?);
- model yang tersedia di `/v1/models` dan capability/context di
  `config/ai/models.yaml`;
- log `$GH0ST_ROOT/state/router-usage.jsonl`.

Jika butuh cloud untuk capability tertentu, aktifkan provider cloud dan
pastikan transport tier benar. Jika butuh local-only, hapus tuntutan
capability yang tidak dimiliki model lokal.

## OmniRoute tidak terhubung

Default local memakai `transport: direct` ke llama.cpp, bukan OmniRoute.
Hanya ubah transport ke `omniroute` setelah OmniRoute berjalan di
`http://127.0.0.1:20128` dan profile local/cloud dikonfigurasi. Cek
`GH0ST_OMNIROUTE_ENDPOINT` dan `OMNIROUTE_API_KEY`.

## HexStrike MCP gagal

```sh
gh0st-ai mcp test hexstrike
gh0st-ai mcp start hexstrike
gh0st-ai mcp logs hexstrike
```

Pastikan venv `$HEX_ENV/bin/python` ada dan `hexstrike_mcp_modular.py` ada.
Jika `pip install` gagal saat setup, ulangi manual di venv:

```sh
/opt/gh0st-pi/tools/hexstrike-ai/hexstrike-env/bin/pip install \
  -r /opt/gh0st-pi/tools/hexstrike-ai/requirements.txt
```

Jangan jalankan `hexstrike_server.py` langsung.

## `pi mcp list` kosong / belum sinkron

```sh
gh0st-ai mcp sync
pi mcp list
```

Jika `pi` tidak ditemukan, pastikan `pi --version` berjalan sebagai user biasa.
Pi >= 1.5 memiliki perintah `pi mcp`; versi lama perlu ekstensi adapter.

## Skill tidak terbaca Pi / `skills check` melaporkan error

```sh
gh0st-ai skills list
gh0st-ai skills check
```

Pastikan frontmatter `description` yang berisi `": "` dibungkus tanda kutip:
`description: "Panduan: isi."`. Tanpa kutip, loader Pi (YAML) menolak skill
dengan pesan `Nested mappings are not allowed in compact mappings`. Cek juga
nama unik, lowercase `a-z0-9-`, dan file berada di
`~/.pi/agent/skills/gh0st-pi/<nama>/SKILL.md`.

## Browser automation tidak tersedia

`gh0st-ai browser status`. Pasang Firefox dan GeckoDriver:

```sh
sudo xbps-install -S firefox geckodriver
```

Jika paket `geckodriver` tidak tersedia, pasang manual dan atur path di
`hexstrike-ai/config/browser.yaml`.

## One-line installer gagal mengunduh

- Cek URL ref: branch memakai `heads/<ref>`, tag `vX.Y.Z` memakai `tags/<ref>`;
  untuk tag lain set `GH0ST_REF_KIND=tags`.
- Jika checksum diisi, pastikan cocok dengan arsip.
- Direktori sementara dibersihkan otomatis.

## `uninstall.sh` menolak menghapus

Uninstaller menolak path kritis dan home user. Jika memakai `GH0ST_ROOT`
kustom tanpa state file, gunakan `--force` setelah memeriksa lokasi.
`--keep-models` mempertahankan model; `--purge-workspace` menghapus workspace.
`--try-pi-uninstall` hanya melepas ekstensi Pi yang dicatat setup di state file.

## Node terlalu tua untuk Pi

Pi butuh Node >= 22.19. Upgrade `nodejs`, lalu jalankan ulang setup atau pasang
Pi manual sebagai user.
