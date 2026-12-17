# Kontribusi

## Alur kerja

1. Pahami audit dan struktur di `docs/architecture/`.
2. Ubah satu komponen per perubahan; jangan mencampur refactor besar dengan
   fitur baru.
3. Pertahankan kompatibilitas dengan T4n OS / Void Linux (POSIX sh, xbps,
   runit, glibc).
4. Jangan menghapus implementasi yang masih berfungsi tanpa evaluasi.
5. Jangan membuat file placeholder hanya agar struktur terlihat lengkap.
6. Jangan menulis dokumentasi untuk fitur yang belum ada.

## Sebelum mengubah

- Root proyek selalu `gh0st-pi`; `hexstrike-ai/` adalah subsistem, bukan root.
- Jangan membuat router kedua, MCP controller kedua, atau Selenium terpisah di
  agen.
- Jangan menambah dependency tanpa alasan; cek library standar dan paket sistem.
- Jangan memasukkan API key/token/secret ke repo, test, atau log.

## Setelah mengubah

- Jalankan pemeriksaan terkecil yang mencakup perubahan (lihat
  `docs/testing/testing.md`).
- Jika mengubah installer, uji juga `uninstall.sh --dry-run` dan `sh -n`.
- Jika mengubah routing, tambah/ubah test same-tier dan local-only.
- Jika mengubah MCP, uji enable/disable/sync tanpa server nyata (fake runner).
- Perbarui dokumentasi yang terdampak.

## Gaya commit/pesan

Sebut alasan perubahan, bukan hanya daftar file. Jangan push/deploy tanpa
diminta.
