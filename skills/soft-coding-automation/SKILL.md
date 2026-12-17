---
name: soft-coding-automation
description: "Panduan Python, POSIX shell, automation, mini tools, dan website tooling: modular, ringan, dependency minimal, error handling jelas, shellcheck dan type checking bila relevan."
---

# Soft Coding & Automation

Gunakan skill ini untuk Python, POSIX shell, automation, mini tools, glue code,
dan website tooling.

## Standar umum

- Modular: satu file/fungsi satu tanggung jawab; hindari duplikasi.
- Ringan: pakai library standar sebelum menambah dependency.
- Error handling jelas: pesan menyebut penyebab dan langkah perbaikan.
- Jangan menaruh secret/API key di kode, test, atau log.
- Sertakan cara menjalankan dan cara menguji.

## Python

- Target Python 3.9+; gunakan type hint pada fungsi publik.
- Utamakan `pathlib`, `argparse`, `json`, `urllib`, `subprocess` dari stdlib.
- `subprocess.run([...], capture_output=True, text=True, timeout=...)`;
  jangan `shell=True` dengan input tidak terpercaya.
- Pakai virtual environment; jangan `--break-system-packages`.
- Pisahkan logika dari CLI; CLI hanya validasi argumen dan format output.
- Exit code konsisten: 0 sukses, 1 error, 2 argumen salah.
- Jika relevan, jalankan `python3 -m compileall`, `pytest`, atau `mypy`/`ruff`.

Contoh struktur:

```python
def load_config(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"config tidak ditemukan: {path}")
    except ValueError as exc:
        raise SystemExit(f"config tidak valid: {path}: {exc}")
```

## POSIX Shell

- Shebang `#!/bin/sh`; jangan pakai fitur bash di luar POSIX.
- `set -eu`; tangani pipe gagal bila perlu (`set -o pipefail` hanya di shell
  yang mendukung; jangan dipaksakan di POSIX murni).
- Selalu kutip variabel: `"$var"`, `"$@"`, `"${1:-}"`.
- Gunakan `trap cleanup 0 HUP INT TERM` untuk direktori sementara.
- Periksa exit code; jangan abaikan dengan `|| true` tanpa alasan.
- `command -v tool >/dev/null 2>&1` untuk deteksi dependency.
- Jalankan `shellcheck -s sh script.sh` dan `sh -n script.sh` bila tersedia.

## Website tooling

- HTML semantik dan valid; CSS sederhana dan responsif.
- Sanitasi input; jangan render input pengguna sebagai HTML mentah.
- Hindari framework berat untuk alat kecil; gunakan HTML/CSS/JS standar.
- Uji halaman secara manual atau via browser automation untuk alur yang relevan.

## Automation

- Idempoten: aman dijalankan ulang.
- Log jelas per tahap; jangan gunakan `exit` di dalam fungsi library.
- Timeout dan retry untuk operasi jaringan; jangan retry tanpa batas.
- Validasi path absolut dan tolak path berbahaya sebelum `rm -rf`.
- Backup file pengguna sebelum mengubahnya.

## Selesai bila

- `sh -n`/`shellcheck` dan compile/test lulus.
- Happy path dan minimal satu jalur error diperiksa.
- Instruksi menjalankan tersedia.
