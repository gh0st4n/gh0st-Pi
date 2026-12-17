# Evaluasi Optimasi Tambahan

Evaluasi dilakukan pada Desember 2026 dengan memeriksa repository/dokumentasi
resmi dan kebutuhan gh0st-Pi (T4n OS / Void Linux, model lokal 4B-8B, RAM 16 GB).
Tidak ada komponen di bawah yang dipasang otomatis oleh `setup.sh`.

| Teknologi | Fungsi | Resource / kompatibilitas | Keputusan |
|---|---|---|---|
| OmniRoute | Gateway OpenAI-compatible multi-provider, fallback, usage tracking | Node/npm, default port 20128; perlu bind `127.0.0.1` dan API key | **Opsional** lewat transport `omniroute` di `config/routing/routing.yaml`; bukan dependency wajib; tidak diunduh setup |
| 9Router | Gateway OpenAI-compatible, fallback subscription/cheap/free | Node 20+; default password `123456`, `REQUIRE_API_KEY=false`, Docker bind semua interface | **Tidak diintegrasikan**; tumpang tindih dengan OmniRoute dan default keamanannya lemah |
| Codebase Memory MCP | Index kode lokal (SQLite/knowledge graph) lewat MCP | Binary native C, 17 tool MCP; contoh pengukuran publik ~8.2k token definisi tool | **Opsional, disabled** di `config/mcp/servers.yaml`; terlalu besar untuk context 16k bila aktif default; aktifkan manual hanya untuk repo besar |
| find-skill (carlosfrias) | Extension Pi untuk mencari dan memasang skill dari SkillsMP/skills.sh | Butuh jaringan; memasang skill pihak ketiga | **Tidak diintegrasikan**; skill eksternal harus diaudit dulu. Discovery lokal dipakai: loader Pi + `gh0st-ai skills` |
| Ponytail | Ruleset/extension Pi agar agent menulis kode minimal | Extension menyuntik aturan tiap turn + hook Node; tumpang tindih dengan skill coding gh0st-Pi | **Tidak dipasang default**; prinsip hemat dependency sudah ada di `soft-coding-automation` dan `hard-coding-systems` |
| Caveman | Skill/CLI untuk memperpendek prosa dan output tool | Menambah lapisan skill/proxy; tumpang tindih dengan RTK dan aturan skill ringkas | **Tidak diintegrasikan**; belum ada pengukuran dampak pada model lokal |
| RTK | Proxy CLI (Rust) pemendek output perintah | Binary Rust + plugin Pi; lapisan proxy tambahan | **Tidak diintegrasikan**; evaluasi ulang bila output tool terbukti memenuhi context |
| Headroom | (belum terverifikasi) | Tidak ada repository resmi yang terkonfirmasi dari pencarian | **Belum dievaluasi / tidak diintegrasikan**; jangan pasang tanpa sumber yang jelas |
| REA (morluto/rea) | Sumber skill reverse engineering (ELF, PE, APK, firmware) | Ekstensi Node dengan syarat versi; gh0st-Pi sudah punya `reverse-engineering` dan adapter HexStrike | **Tidak dipasang**; dipakai sebagai referensi isi skill, bukan dependency |
| OmniRoute vs 9Router | Perbandingan gateway hybrid | Lihat catatan di atas | OmniRoute tetap kandidat gateway opsional; 9Router tidak dipilih |

## Alasan ringkas

- Router gh0st-Pi sudah menetapkan tier lebih dulu (`local`/`cloud`, fallback
  same-tier). Gateway hanya memilih provider di dalam tier, jadi tidak perlu
  gateway kedua atau auto-route global.
- Context model lokal 4B-8B terbatas. Default saat ini: satu model GGUF,
  satu MCP aktif (`hexstrike`, `exposure: deferred`), dan skill ringkas
  (~0,5-0,75 ribu token per skill, total ~4 ribu token bila semuanya dimuat).
- Setiap komponen tambahan harus lolos audit sumber, dependency, dan
  pengukuran resource sebelum diaktifkan.
