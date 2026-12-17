# Skills

Skill adalah panduan kerja ringkas berbasis `SKILL.md` di `skills/*/SKILL.md`.
Pi memuatnya berdasarkan konteks dari `~/.pi/agent/skills/gh0st-pi/`.

## Format

Frontmatter wajib `name` dan `description`, mengikuti batas Pi 1.5:

| Field | Aturan |
|---|---|
| `name` | lowercase `a-z`, `0-9`, tanda hubung tunggal; maksimal 64 karakter |
| `description` | wajib, maksimal 1024 karakter; bila berisi `": "`, bungkus dengan tanda kutip (`"..."`) |
| Panjang file | disarankan <= 150 baris (peringatan, bukan error) |

Nilai di atas divalidasi oleh `gh0st-ai skills check` dengan aturan yang sama
dengan loader Pi (`dist/core/skills.js`). `description` tanpa tanda kutip yang
mengandung `": "` ditolak karena loader Pi membaca frontmatter sebagai YAML
("Nested mappings are not allowed").

## Daftar skill

| Skill | Baris | Byte | Estimasi token | Fokus |
|---|---:|---:|---:|---|
| `bug-bounty-reporter` | 72 | 2079 | ~519 | format laporan, bukti, redaksi |
| `code-review-security` | 81 | 2924 | ~731 | Semgrep/Bandit, sink berbahaya, validasi input |
| `hard-coding-systems` | 75 | 2985 | ~746 | C/C++/Zig/assembly, sanitizer, memory, build |
| `reverse-engineering` | 67 | 2549 | ~637 | triage ELF/PE/APK/firmware, proteksi, laporan |
| `soft-coding-automation` | 72 | 2843 | ~710 | Python, POSIX shell, automation, website tooling |
| `web-security` | 65 | 2781 | ~695 | checklist OWASP web/API, scope, bukti |
| **Total** | **432** | **16161** | **~4038** | |

Pengukuran diambil dengan `gh0st-ai skills list`. Estimasi token = byte / 4;
nilai sebenarnya bergantung pada tokenizer model. Satu skill hanya ~0,5-0,75
ribu token, jadi cukup untuk context model lokal 16k selama Pi memuat skill
yang relevan saja.

## Perintah

```sh
gh0st-ai skills list                     # daftar skill + ukuran
gh0st-ai skills check                    # validasi metadata dan ukuran
gh0st-ai skills match "uji XSS dan SSRF pada API"
gh0st-ai skills show web-security
pi --skill skills/web-security           # muat manual satu skill
```

`match` memberi skor kata kunci dari nama (bobot 4), description (2), dan isi
(1), lalu menampilkan paling banyak 3 skill. Perintah ini hanya membaca
metadata; isi `SKILL.md` tidak dimuat sampai dipilih. Keenam skill juga sudah
divalidasi dengan loader skill asli Pi 1.5.2 (`loadSkillsFromDir`): 6 skill
terbaca, 0 diagnostic.

## Discovery

- Pi sudah mendukung discovery skill bawaan dari
  `~/.pi/agent/skills/` dan `.pi/skills/` (frontmatter `name`/`description`).
- `integrations/skills.py` menambahkan validasi metadata, pengukuran ukuran,
  dan pencarian lokal untuk CLI/doctor.
- `gh0st-ai doctor` melaporkan jumlah skill, baris, estimasi token, dan issue.
- Tidak ada unduhan atau pemasangan skill eksternal otomatis. Skill baru harus
  diperiksa sumber, isi, dan dependency-nya sebelum ditambahkan.

## Evaluasi optimasi

Lihat [optimizations.md](optimizations.md) untuk keputusan tentang `find-skill`,
Ponytail, Caveman, RTK, Headroom, Codebase Memory MCP, REA, 9Router, dan
OmniRoute.
