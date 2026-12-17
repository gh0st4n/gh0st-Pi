---
name: web-security
description: "Checklist pengujian keamanan web dan API yang terotorisasi: OWASP, autentikasi, SQLi, XSS, SSRF, SSTI, XXE, CSRF, IDOR, bukti temuan, dan pembatasan scope."
---

# Web & API Security

Gunakan skill ini hanya untuk target yang Anda miliki, CTF, atau memiliki izin
tertulis. Semua pengujian wajib dibatasi oleh scope HexStrike.

## Sebelum menguji

1. Konfirmasi scope dan target yang diizinkan (`config/scope.yaml` atau
   `HEXSTRIKE_SCOPE_FILE`).
2. Mulai dari metode pasif/recon; hindari DoS, brute force agresif, dan
   perubahan data tanpa approval.
3. Catat baseline request/response dan waktu pengujian.
4. Jangan menguji sistem pihak ketiga yang muncul di halaman target.

## Checklist OWASP ringkas

- Authentication: default credential, password policy, MFA, login rate limit,
  session fixation.
- Session: cookie `HttpOnly`/`Secure`/`SameSite`, expiry, logout invalidasi,
  JWT `alg=none`/weak secret/expired token.
- Access control: IDOR, akses horisontal/vertikal, forced browsing, mass
  assignment, CORS misconfiguration.
- Injection: SQLi (error, boolean, time-based), NoSQLi, command injection,
  template injection (SSTI), LDAP/XPath injection.
- XSS: reflected, stored, DOM XSS; periksa sink (innerHTML, eval, location).
- SSRF: parameter URL, redirect, DNS rebinding, metadata cloud.
- XXE: parser XML, file upload SVG/XML.
- File upload: ekstensi, MIME, path traversal, executable upload.
- CSRF: token, SameSite, state-changing GET.
- Business logic: race condition, coupon/payment, IDOR pada proses.
- Information disclosure: error stack trace, debug endpoint, backup/.git,
  header keamanan.
- API: discovery OpenAPI/Swagger, GraphQL introspection, rate limit, pagination
  abuse, IDOR, broken object level authorization.

## Alat HexStrike

- Aktifkan MCP: `gh0st-ai mcp enable hexstrike`, lalu
  `gh0st-ai mcp start hexstrike`.
- Agent: `web_security`, `api_security`, `recon`, `browser`, `bug_bounty`.
- `browser_control` dapat membuka halaman, inspeksi DOM/request, screenshot,
  dan analisis client-side; butuh Firefox + GeckoDriver.
- Tool eksternal (nmap, nuclei, ffuf, sqlmap) hanya dipakai sesuai scope dan
  ketersediaan; tool yang tidak ada harus dilaporkan, bukan dianggap gagal total.
- Aksi sensitif (submit form, eksekusi script, scan aktif) butuh approval token.

## Bukti temuan

Setiap temuan menyertakan:
- URL/endpoint dan metode.
- Request dan response minimal yang bisa direproduksi (redact cookie/secret).
- Dampak konkret dan prasyarat.
- Screenshot/DOM/evidence path bila ada.
- Tingkat kepastian; tandai `unverified` bila belum direproduksi manual.

Jangan mengklaim XSS/SQLi/SSRF dari satu sinyal tanpa verifikasi.

## Pelaporan

Gunakan skill `bug-bounty-reporter` untuk format laporan akhir.
