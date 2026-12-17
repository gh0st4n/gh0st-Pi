---
name: reverse-engineering
description: "Panduan reverse engineering binary ELF, PE, APK, dan firmware: triage, strings, disassembly, decompile, analisis proteksi, dan dokumentasi temuan."
---

# Reverse Engineering

Gunakan skill ini untuk analisis binary yang Anda miliki atau diizinkan untuk
diuji, termasuk malware, CTF, dan riset kerentanan. Hanya analisis sampel di
lingkungan lab/terisolasi.

## Triage awal

```sh
file target
sha256sum target
readelf -h target; readelf -l target; readelf -s target | head
strings -n 6 target | head -100
checksec --file=target 2>/dev/null || true
```

Untuk PE gunakan `file`, `objdump -x`, `strings -el`; untuk APK gunakan
`unzip -l`, `apktool` (bila ada), `jadx` (bila ada); untuk firmware cek header,
`binwalk`, entropi, dan filesystem yang bisa diekstrak.

## Alur ELF / binary

1. Identifikasi arsitektur, ABI, entry point, dan linked library.
2. Cari simbol/import yang menarik (`read`, `send`, `system`, `exec*`,
   crypto, network, file path).
3. Petakan fungsi utama lewat disassembly (`objdump -d`, `radare2`, `ghidra`).
4. Decompile dengan Ghidra/radare2 bila tersedia.
5. Catat input, transformasi (encoding/enkripsi), dan output.
6. Untuk exploit: identifikasi offset crash, mitigasi (NX, PIE, canary,
   RELRO), lalu susun PoC di lingkungan lokal.
7. Verifikasi temuan dengan pengujian ulang; jangan mengklaim dari satu sinyal.

## Proteksi yang dicatat

- NX, PIE, stack canary, RELRO, FORTIFY, ASLR.
- Stripped/not stripped; packed/UPX; anti-debug; anti-VM.
- Dynamic loading, syscall langsung, thread, seccomp.

## Integrasi gh0st-Pi

- HexStrike menyediakan agent `reverse_engineering` dan `exploit_research`
  melalui MCP `hexstrike` (aktifkan dengan `gh0st-ai mcp enable hexstrike` dan
  jalankan API dengan `gh0st-ai mcp start hexstrike`).
- Tool adapter: strings, objdump, radare2, ghidra, gdb, pwntools, angr,
  binwalk, checksec. Jika tool tidak terpasang, catat dan lanjutkan dengan tool
  yang ada.
- Browser tidak relevan untuk analisis binary statis.

## Keamanan analisis

- Jalankan sampel di lab/VM tanpa data pribadi dan tanpa jaringan produksi.
- Jangan menjalankan sampel untrusted sebagai root.
- Kodifikasi payload hanya untuk target yang diizinkan; gunakan approval gate
  HexStrike untuk aksi aktif.

## Format laporan RE

- Hash SHA256, ukuran, format, arsitektur.
- Ringkasan perilaku (jaringan, file, proses, persistensi).
- Fungsi/alamat penting dan bukti (disassembly/string).
- Mitigasi dan tingkat kesulitan.
- Batasan analisis (apa yang belum diverifikasi).
