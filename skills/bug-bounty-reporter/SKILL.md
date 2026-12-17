---
name: bug-bounty-reporter
description: "Format laporan bug bounty standar: Title, Summary, Description, Steps to Reproduce, Impact, Evidence, Remediation; ringkas, dapat diproduksi ulang, dan redact data sensitif."
---

# Bug Bounty Reporter

Gunakan skill ini untuk menulis laporan temuan yang jelas dan dapat
direproduksi. Tulis dalam bahasa target program; gunakan bahasa Inggris bila
program berbahasa Inggris.

## Format wajib

```markdown
# Title
<Dampak teknis dalam satu kalimat, mis. "Stored XSS pada kolom profil admin">

## Summary
<Satu paragraf: apa, di mana, dampak utama.>

## Description
<Penjelasan singkat komponen/endpoint dan akar masalah.>
- Target: https://app.example.com
- Endpoint: /api/v1/profile
- Parameter: bio
- Jenis: Stored XSS

## Steps to Reproduce
1. Login sebagai user biasa.
2. Kirim request berikut:
   ```http
   PUT /api/v1/profile HTTP/1.1
   Host: app.example.com
   Content-Type: application/json

   {"bio": "<payload>"}
   ```
3. Buka halaman profil admin.
4. Amati <hasil>.

## Impact
<Konsekuensi nyata: session theft, akses data, perubahan data, RCE, dll.>

## Evidence
- Screenshot/DOM/artifact: <path atau deskripsi>
- Request/response bukti (redact cookie/token):
  ```
  ...
  ```

## Remediation
<Perbaikan spesifik: encoding output, parameter binding, allowlist URL,
invalidasi session, dll.>
```

## Aturan kualitas

- Judul menyebut dampak, bukan nama tool.
- Langkah reproduksi bernomor dan cukup untuk orang lain mengulang.
- Bukti minimal dan relevan; jangan menempel dump berlebihan.
- Redact cookie, token, PII, dan data pelanggan.
- Bedakan temuan terverifikasi dan sinyal yang belum dipastikan.
- Jelaskan dampak aktual, bukan hanya "berbahaya".
- Jelaskan mitigasi yang sudah diuji.
- Sertakan severity (CVSS atau kategori program) bila relevan.

## Sebelum mengirim

- Ulangi langkah reproduksi dari awal.
- Pastikan target dan data berada dalam scope program.
- Hapus data uji yang Anda buat bila aman; jangan menghapus data orang lain.
- Simpan bukti (screenshot, HTTP) di luar laporan bila berukuran besar.
