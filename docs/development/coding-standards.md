# Standar Koding

## POSIX Shell

- `#!/bin/sh`, `set -eu`, kutip semua variabel.
- Satu modul `src/*.sh` satu tanggung jawab; jangan menaruh `exit` di fungsi
  library (gunakan `err`/`warn` yang sesuai).
- Validasi path absolut dan tolak path berbahaya sebelum operasi destruktif.
- Jangan jalankan perintah privileged tanpa kebutuhan; gunakan `run_as` untuk
  langkah user biasa.
- `sh -n` wajib lulus; `shellcheck -s sh` bila tersedia.

## Python

- Kompatibel Python 3.9+; type hint pada fungsi publik.
- Stdlib-first; PyYAML hanya untuk membaca YAML config.
- Error domain yang jelas (`ConfigError`, `RoutingError`,
  `MCPRegistryError`), exit code konsisten di CLI.
- Jangan log isi prompt atau secret; redact nilai env rahasia.
- Test dengan `unittest`; mock server HTTP lokal untuk routing, fake runner
  untuk Pi/MCP.

## Keamanan

- Bind default `127.0.0.1`; jangan ekspos layanan ke jaringan tanpa
  konfigurasi eksplisit.
- Secret hanya dari environment; file state override mode 600.
- Aksi sensitif HexStrike lewat approval gate; scope selalu diperiksa.
- Service llama berjalan sebagai user sistem `_llama`, binari milik root.

## Resource

- Hanya unduh model yang diminta (default 1 model).
- Hanya MCP enabled yang disinkronkan; tidak ada server yang menyala otomatis.
- Timeout dan retry terbatas untuk semua panggilan jaringan.
- Hindari dependency berat; pertimbangkan RAM 16 GB dan model 4B-8B.
