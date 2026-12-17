---
name: code-review-security
description: "Review keamanan kode dengan static analysis dan penelusuran sink berbahaya: Semgrep, Bandit, input validation, deserialization, command injection, dan memory safety."
---

# Code Review Security

Gunakan skill ini untuk review kode keamanan defensif dan audit statis.

## Alur kerja

1. Tentukan lingkup: file, bahasa, dan pertanyaan review.
2. Pahami entry point: HTTP handler, CLI, parser file, IPC, queue, webhook.
3. Petakan input tidak terpercaya sampai sink berbahaya.
4. Jalankan analyzer yang tersedia.
5. Laporkan temuan dengan bukti `file:line`, dampak, dan perbaikan.

## Alat static analysis

- Semgrep (multi-bahasa):

```sh
semgrep --config=p/security-audit --config=p/owasp-top-ten <path>
```

- Bandit (Python):

```sh
bandit -r <path> -q
```

- C/C++: `clang-tidy`, `cppcheck`, `scan-build`; lihat juga skill
  `hard-coding-systems`.
- Dependency: `pip-audit`, `npm audit` bila tersedia.
- Jangan mengabaikan error alat karena config; catat bila alat tidak terpasang.

## Sink berbahaya yang diperiksa

- Command injection: `shell=True`, `os.system`, `subprocess` dengan string,
  `eval`/`exec`, template shell, backtick.
- SQL injection: query dibangun dengan format/f-string; seharusnya parameter
  binding.
- Path traversal: `../`, path dari user digabung tanpa normalisasi dan cek
  prefix yang aman.
- Unsafe deserialization: `pickle.loads`, `yaml.load` tanpa SafeLoader,
  `marshal`, deserialization Java/PHP/.NET, `eval` pada data.
- SSTI: template user-controlled dirender; `render_template_string`.
- SSRF: fetch URL dari user tanpa allowlist/protokol pembatasan.
- XSS: output tanpa escaping; `innerHTML`, `dangerouslySetInnerHTML`,
  `document.write`.
- XXE: parser XML dengan external entities aktif.
- Secrets: token/hardcoded key di kode, log, skrip.
- Authz: endpoint tanpa cek autentikasi/otorisasi; IDOR; mass assignment.
- Memory safety: buffer overflow, use-after-free, double free, integer overflow,
  format string.
- Crypto: MD5/SHA1 untuk password, ECB, nonce reuse, perbandingan secret tidak
  constant-time.
- Race condition: TOCTOU file, check-then-use, lock hilang.

## Input validation

Periksa validasi tipe, panjang, rentang, encoding, dan daftar izin. Tolak input
yang tidak valid di batas sistem; jangan hanya mengandalkan validasi di UI.

## Format temuan

- Judul singkat.
- Lokasi `file:line`.
- Severity (Critical/High/Medium/Low/Info) dan confidence.
- Skenario serangan singkat (data dari mana, sampai sink apa).
- Bukti: potongan kode minimal, output alat.
- Perbaikan konkret dan test regresi.

Jangan menulis PoC yang merusak target atau mengeksekusi payload di luar
lingkungan yang diizinkan. Review kode bukan izin untuk menyerang sistem.

## Selesai bila

- Semua file dalam lingkup diperiksa.
- Alat yang tersedia dijalankan dan hasilnya dicatat.
- Temuan memiliki bukti dan perbaikan; false positive ditandai jelas.
