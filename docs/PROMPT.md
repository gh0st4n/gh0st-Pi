# Membangun Ulang gh0st-Pi — Unified Project Prompt

## 1. Tujuan Proyek

Bangun ulang dan integrasikan **gh0st-Pi**, sebuah ekosistem AI Agent modular yang berpusat pada Pi Coding Agent, dengan fokus pada:

1. Lightweight dan efisien untuk penggunaan lokal.
2. Hard Coding: C, C++, Zig, Assembly, low-level programming, OS, kernel, exploit development, vulnerability research, dan reverse engineering.
3. Soft Coding: Python, POSIX Shell, website development, mini tools, dan automation.
4. Web Hacking, API Security, Binary Hacking, dan Bug Bounty.
5. Pengembangan ekosistem T4n Labs.
6. Integrasi AI lokal dan cloud dengan sistem routing yang terkontrol.

Proyek harus berjalan secara native pada **T4n OS / Void Linux (glibc)**.

Jangan hanya membuat kumpulan script atau wrapper yang berjalan sendiri-sendiri. Tujuan utamanya adalah membangun satu ekosistem yang komponen-komponennya benar-benar terintegrasi, dapat berkomunikasi, dan berbagi konfigurasi serta layanan yang sama.

---

## 2. Instruksi Awal: Audit Sebelum Mengubah

Sebelum melakukan implementasi:

1. Periksa seluruh struktur repository dari root proyek `gh0st-pi`.
2. Baca `README.md`, dokumentasi, konfigurasi, script setup, uninstall, seluruh modul `src/`, dan implementasi HexStrike AI.
3. Identifikasi fungsi setiap file, hubungan antar-modul, entry point, dependency, service, serta alur komunikasi yang sudah tersedia.
4. Periksa kode yang duplikat, tidak digunakan, belum selesai, atau hanya berupa placeholder.
5. Periksa integrasi Pi, llama.cpp, HexStrike AI, Browser Agent, dan MCP.
6. Identifikasi masalah arsitektur, bug, konfigurasi yang tidak konsisten, serta fitur yang belum benar-benar terhubung.
7. Buat rencana perubahan berdasarkan hasil audit.

**Jangan langsung menulis ulang seluruh proyek.** Pertahankan implementasi yang masih baik dan lakukan refactoring secara terukur.

Jangan menganggap fitur sudah terintegrasi hanya karena file, class, konfigurasi, atau nama modulnya sudah tersedia. Verifikasi bahwa alur eksekusinya benar-benar bekerja.

Gunakan root proyek `gh0st-pi` sebagai satu-satunya root pengembangan. Jangan menjadikan `hexstrike-ai/` sebagai root proyek utama.

---

## 3. Struktur dan Organisasi Proyek

Pertahankan struktur yang sudah ada jika masih relevan, tetapi rapikan agar tanggung jawab setiap komponen jelas.

Struktur tingkat atas yang diharapkan:

```text
gh0st-pi/
├── bin/
│   ├── gh0st-ai
│   ├── gh0st-hexstrike
│   └── hexstrike_local.py
│
├── config/
│   ├── ai/
│   ├── routing/
│   ├── mcp/
│   ├── agents/
│   └── browser/
│
├── docs/
│   ├── architecture/
│   ├── installation/
│   ├── configuration/
│   ├── development/
│   ├── integrations/
│   ├── routing/
│   ├── troubleshooting/
│   └── testing/
│
├── src/
│   ├── common.sh
│   ├── config.sh
│   ├── preflight.sh
│   ├── gpu.sh
│   ├── deps.sh
│   ├── llama.sh
│   ├── models.sh
│   ├── env.sh
│   ├── uv.sh
│   ├── service.sh
│   ├── pi.sh
│   ├── hexstrike.sh
│   ├── finalize.sh
│   └── helpers.sh
│
├── integrations/
│   ├── browser_automation/
│   ├── mcp/
│   ├── routing/
│   └── providers/
│
├── scripts/
│   ├── mcp/
│   ├── routing/
│   └── maintenance/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
│
├── hexstrike-ai/
│   └── ...
│
├── setup.sh
├── uninstall.sh
├── README.md
└── LICENSE
```

Struktur tersebut merupakan target organisasi, bukan instruksi untuk memindahkan semua file secara membabi buta.

Ketentuan:

- Semua dokumentasi proyek utama harus terpusat di `docs/`.
- Semua pengujian proyek utama harus terpusat di `tests/`.
- Konfigurasi harus dipisahkan berdasarkan fungsi.
- Script instalasi dan uninstall harus tetap modular.
- Integrasi eksternal harus mempunyai batas tanggung jawab yang jelas.
- Hindari duplikasi konfigurasi dan implementasi.
- Jangan membuat direktori atau file baru tanpa alasan yang jelas.
- Sesuaikan struktur aktual berdasarkan hasil audit.

---

## 4. Teknologi Utama

### Bahasa dan scripting

- POSIX Shell (`sh`) untuk setup, uninstall, provisioning, dan CLI.
- Python untuk backend, agent, integrasi, automation, serta MCP.
- Zig, C, dan C++ sebagai bahasa pengembangan yang didukung oleh coding workflow.

### Sistem operasi

- T4n OS / Void Linux (glibc).
- XBPS sebagai package manager.
- runit untuk manajemen service.
- Gunakan `sv`, `chpst`, dan `svlogd` sesuai kebutuhan.

### AI lokal

- llama.cpp sebagai engine inferensi lokal.
- Model GGUF.
- CPU, CUDA, Vulkan, dan ROCm jika tersedia dan kompatibel.
- Pi Coding Agent sebagai antarmuka utama pengguna.

### Dependency management

- npm untuk Pi dan extension.
- Python `venv` atau Astral `uv` untuk dependency Python.
- `curl` dan `sha256sum` untuk download serta verifikasi integritas artefak.

Jangan menambahkan dependency berat jika fungsi yang sama dapat dilakukan menggunakan library standar atau dependency yang sudah tersedia.

---

## 5. Integrasi Pi Coding Agent

Pi merupakan antarmuka utama untuk seluruh ekosistem gh0st-Pi.

Integrasikan:

### Extension inti

- `pi-llama-cpp`: jalur inferensi langsung ke llama.cpp.
- `pi-mcp-adapter`: koneksi ke server MCP.
- `pi-web-access` atau mekanisme Web Search & Fetch.
- `pi-subagents`: opsional untuk model yang mampu menangani multi-agent workflow.

Jangan memasang atau menjalankan extension tanpa memeriksa kompatibilitas dan kebutuhan aktualnya.

### Integrasi yang wajib

Pi harus dapat:

1. Menggunakan model lokal melalui gateway atau jalur lokal langsung.
2. Menggunakan model cloud melalui gateway jika diizinkan.
3. Memanggil HexStrike AI.
4. Mengakses Browser Agent.
5. Mengakses MCP server sesuai kebutuhan.
6. Memuat skill berdasarkan konteks pekerjaan.
7. Menggunakan konfigurasi routing yang sama dengan komponen lain.
8. Menampilkan error koneksi dan status provider secara jelas.

Hindari dua jalur inferensi yang menjalankan request yang sama secara bersamaan.

---

## 6. Hybrid AI Routing

Bangun sistem routing yang mendukung model lokal dan cloud dengan kontrol yang jelas.

### Konfigurasi routing yang ditetapkan

```yaml
routing:
  strategy: automatic
  priority: local

  fallback:
    policy: same-tier

  tiers:
    local:
      enabled: true

    cloud:
      enabled: true
```

Nilai di atas adalah gambaran konfigurasi. Implementasi final harus disesuaikan dengan schema yang benar-benar digunakan.

### Prinsip routing

**Routing: Automatic**

Sistem menentukan model dan provider berdasarkan jenis pekerjaan, kebutuhan context, kemampuan model, ketersediaan provider, dan kebijakan penggunaan.

**Priority: Local**

Model lokal menjadi pilihan utama selama mampu menangani pekerjaan dengan kualitas yang memadai.

**Fallback: Same tier**

Fallback hanya boleh dilakukan pada tier yang sama.

Contoh:

```text
Local Model A
    |
    | gagal / tidak tersedia
    v
Local Model B
    |
    | gagal
    v
Laporkan kegagalan
```

Untuk cloud:

```text
Cloud Provider A
    |
    | gagal / quota habis
    v
Cloud Provider B
    |
    | gagal
    v
Laporkan kegagalan
```

Dilarang melakukan perpindahan tier secara diam-diam:

- Local tidak boleh otomatis berpindah ke cloud.
- Cloud tidak boleh otomatis berpindah ke local.
- Kegagalan satu tier tidak boleh menyebabkan request dikirim ke tier lain tanpa keputusan eksplisit dari router atau pengguna.

Jika task membutuhkan kemampuan yang tidak tersedia pada model lokal, router boleh memilih cloud sejak awal apabila kebijakan mengizinkan. Setelah tier cloud dipilih, fallback tetap berada di cloud.

Task yang mengandung data sensitif harus dapat ditetapkan sebagai `local-only`.

### Task Router

Buat satu komponen routing terpusat di gh0st-Pi.

Tanggung jawabnya:

- Menganalisis jenis task.
- Menentukan kebutuhan kemampuan model.
- Menentukan tier lokal atau cloud.
- Memilih model dan provider.
- Memeriksa ketersediaan provider.
- Mengelola fallback dalam tier yang sama.
- Mengelola timeout dan retry.
- Mencatat penggunaan dan error.
- Menjaga kebijakan privasi dan batasan routing.

Gunakan satu router bersama. Jangan membuat task router terpisah di Pi, HexStrike, atau Browser Agent.

### Kategori task

Router setidaknya perlu membedakan:

- General chat.
- Hard coding.
- Soft coding.
- Code review.
- Debugging.
- Reverse engineering.
- Vulnerability research.
- Web security.
- API security.
- Reconnaissance.
- Browser automation.
- Long-context analysis.

Kategori dapat dikembangkan berdasarkan hasil pengujian.

### OmniRoute sebagai Gateway

Evaluasi dan integrasikan **OmniRoute** sebagai gateway model lokal dan cloud.

OmniRoute bertanggung jawab atas:

- OpenAI-compatible API.
- Koneksi ke provider.
- Pemilihan model/provider dalam tier yang telah ditentukan.
- Provider failover.
- Usage tracking.
- Translasi API jika diperlukan.

Arsitektur yang diharapkan:

```text
                Pi Coding Agent
                       |
                       v
                gh0st-Pi Router
                       |
              Select Tier & Policy
                       |
              +--------+--------+
              |                 |
              v                 v
          Local Tier         Cloud Tier
              |                 |
              v                 v
       OmniRoute Local     OmniRoute Cloud
              |                 |
              v                 v
        llama.cpp /        Cloud Providers
        Local Models
```

Pemisahan tier harus benar-benar diterapkan.

Jangan menggunakan global `auto` OmniRoute sebagai satu-satunya mekanisme local-first karena pemilihan otomatis berbasis skor tidak menjamin local selalu diprioritaskan.

Gunakan profil, combo, atau konfigurasi terpisah untuk local dan cloud. Task Router gh0st-Pi menentukan tier terlebih dahulu, kemudian OmniRoute memilih provider dalam tier tersebut.

Gunakan endpoint sesuai konfigurasi aktual. Contoh:

```text
llama.cpp:
http://127.0.0.1:8080/v1

OmniRoute:
http://127.0.0.1:20128/v1
```

Jangan mengasumsikan port tersebut selalu tersedia. Jadikan endpoint dapat dikonfigurasi.

### Integrasi 9Router / OmniRoute

Lakukan evaluasi terhadap 9Router dan OmniRoute sebelum menentukan implementasi final.

Prioritaskan OmniRoute sebagai kandidat gateway hybrid, tetapi jangan menjadikan integrasi gateway sebagai dependency wajib untuk menjalankan gh0st-Pi.

Bandingkan:

- Dukungan provider.
- Dukungan local model.
- OpenAI-compatible API.
- Routing dan fallback.
- Kemampuan mengelola provider.
- Konsumsi resource.
- Kemudahan instalasi pada T4n OS.
- Keamanan credential.
- Kemudahan maintenance.

Jika OmniRoute tidak tersedia atau gagal dijalankan, gh0st-Pi tetap harus dapat menggunakan jalur inferensi lokal langsung melalui `pi-llama-cpp`.

Jangan menjalankan jalur gateway dan direct-local untuk request yang sama secara bersamaan.

### Keamanan routing

- Bind gateway ke localhost secara default.
- Jangan mengekspos dashboard atau API ke jaringan tanpa konfigurasi eksplisit.
- Simpan API key dan credential secara aman.
- Jangan menampilkan secret dalam log.
- Sediakan konfigurasi untuk menonaktifkan cloud sepenuhnya.
- Sediakan mode local-only.
- Jangan mengirim data sensitif ke cloud secara otomatis.

---

## 7. Integrasi HexStrike AI

HexStrike AI merupakan subsistem security research di dalam gh0st-Pi.

Jangan memperlakukan HexStrike sebagai proyek yang terpisah dan tidak terhubung dengan sistem utama.

Pertahankan arsitektur modular yang sudah tersedia, termasuk:

- `agents/`
- `api/`
- `config/`
- `core/`
- `integrations/`
- `mcp_layer/`
- `modules/`
- `services/`
- `tests/`

Audit seluruh implementasi sebelum mengubahnya.

### Agent

Pertahankan dan integrasikan agent yang relevan:

- Recon Agent.
- Web Security Agent.
- API Security Agent.
- Browser Agent.
- Bug Bounty Agent.
- Reverse Engineering Agent.
- Exploit Research Agent.
- Vulnerability Agent.
- Report Agent.

Setiap agent harus menggunakan core, konfigurasi, scope, registry, logging, dan routing bersama.

Jangan membuat implementasi fungsi yang sama berulang kali pada setiap agent.

### Tool integration

Evaluasi integrasi tool yang sudah ada, termasuk:

- Nmap.
- Nuclei.
- ffuf.
- Subfinder.
- SQLmap.
- GDB.
- Ghidra.
- Radare2.
- Pwntools.
- Binutils.
- Burp Suite atau Caido jika tersedia.

Gunakan adapter yang konsisten untuk tool eksternal.

Tool yang tidak terpasang atau tidak tersedia harus menghasilkan pesan yang jelas, bukan membuat seluruh platform gagal.

### Security scope

Pertahankan mekanisme scope dan approval.

Semua aktivitas pengujian harus dibatasi pada target yang memang diizinkan.

Tindakan yang berisiko tinggi atau dapat mengubah sistem target harus membutuhkan approval yang sesuai.

---

## 8. Browser Automation dan WebAgent

Bangun Browser Automation sebagai komponen mandiri yang dapat digunakan oleh seluruh agent.

Gunakan:

- Selenium WebDriver.
- Firefox.
- GeckoDriver.

Gunakan dependency dan browser binary yang tersedia pada sistem jika memungkinkan.

### Struktur modul

Gunakan `browser_automation/` sebagai modul khusus untuk browser automation. Sesuaikan lokasi akhirnya dengan struktur proyek setelah audit.

Komponen minimal:

- Browser Manager.
- WebDriver Controller.
- Session Manager.
- Page Inspector.
- Network Monitor.
- Security Analyzer.
- Browser Tools.
- Exception Handling.
- Configuration dan Schema.

### Integrasi agent

Browser Automation harus dapat digunakan oleh:

- WebSecurityAgent.
- APISecurityAgent.
- ReconAgent.
- BugBountyAgent.
- BrowserAgent.

Jangan mengimplementasikan Selenium secara terpisah di masing-masing agent.

### Fitur

- Membuka URL.
- Navigasi halaman.
- Mengelola session.
- Mengambil informasi DOM.
- Menginspeksi request dan response yang dapat diakses.
- Mengelola cookie dan header sesuai izin.
- Mengambil screenshot.
- Menguji alur autentikasi pada target yang diizinkan.
- Mendukung analisis DOM XSS dan client-side security.
- Menangani timeout dan browser crash.
- Menutup session dan proses dengan benar.

Gunakan Firefox dan GeckoDriver sebagai jalur utama. Jangan menambahkan browser lain tanpa alasan teknis yang jelas.

Browser Agent harus benar-benar terhubung dengan sistem agent, core, tools, dan MCP.

---

## 9. MCP Management

Bangun sistem manajemen MCP terpusat.

Tujuannya adalah membuat Pi dan komponen gh0st-Pi dapat menggunakan MCP server secara konsisten.

### MCP yang dievaluasi

- HexStrike AI MCP.
- Ghidra MCP.
- IDA Pro MCP jika tersedia.
- GDB / Pwntools MCP.
- Burp Suite MCP.
- Caido MCP.
- Browser MCP.
- LSP / Clangd MCP.
- Pyright MCP.
- Git MCP.
- Codebase Memory MCP.

Jangan menganggap semua MCP harus aktif bersamaan.

### MCP Controller

Buat CLI untuk mengelola MCP server.

Contoh antarmuka:

```text
gh0st-ai mcp list
gh0st-ai mcp status
gh0st-ai mcp enable <name>
gh0st-ai mcp disable <name>
gh0st-ai mcp start <name>
gh0st-ai mcp stop <name>
gh0st-ai mcp restart <name>
gh0st-ai mcp logs <name>
gh0st-ai mcp test <name>
```

Perintah di atas adalah rancangan antarmuka. Implementasi harus konsisten dengan CLI yang sudah ada.

Fitur:

- Registry MCP.
- Konfigurasi server.
- Enable dan disable.
- Start dan stop jika server mendukung lifecycle tersebut.
- Health check.
- Status koneksi.
- Logging.
- Validasi konfigurasi.
- Integrasi dengan Pi.
- Lazy loading jika memungkinkan.

Jangan menjalankan semua MCP server saat startup.

Aktifkan hanya MCP yang diperlukan agar context window model lokal tidak dipenuhi skema tool yang tidak relevan.

### Perbedaan MCP dan Gateway

Jangan mencampuradukkan fungsi MCP dengan OmniRoute.

- MCP digunakan untuk integrasi tools dan kemampuan eksternal.
- OmniRoute digunakan sebagai gateway inferensi LLM.

Keduanya merupakan subsistem berbeda.

---

## 10. Skills dan Skill Discovery

Gunakan sistem skill berbasis `SKILL.md`.

Skill harus ringkas, modular, dan dimuat hanya saat relevan.

Target maksimal sekitar 150 baris per skill jika memungkinkan, terutama untuk model lokal berukuran kecil.

### Skill yang perlu disediakan

#### Hard Coding Systems

Mencakup:

- C.
- C++.
- Zig.
- Assembly.
- Memory management.
- Low-level debugging.
- Compiler dan linker.
- Performance optimization.

Standar:

- Compiler warning ketat.
- Error handling eksplisit.
- Memory safety.
- Bounds checking.
- Sanitizer.
- Static analysis.
- Pengujian sebelum kode dianggap selesai.

Gunakan flag seperti `-Wall`, `-Wextra`, `-Werror`, dan sanitizer jika sesuai dengan compiler dan proyek.

Jangan memaksakan flag yang tidak kompatibel dengan Zig atau toolchain tertentu.

#### Soft Coding Automation

Mencakup:

- Python.
- POSIX Shell.
- Automation.
- Mini tools.
- Glue code.
- Website tooling.

Standar:

- Modular.
- Ringan.
- Dependency minimal.
- Error handling jelas.
- ShellCheck untuk script shell.
- Type checking dan linting jika relevan.

#### Code Review Security

Mencakup:

- Static analysis.
- Semgrep.
- Bandit.
- Dangerous sinks.
- Input validation.
- Unsafe deserialization.
- Command injection.
- Memory safety.

#### Reverse Engineering

Evaluasi REA (`morluto/rea`) sebagai sumber skill untuk:

- ELF dan PE.
- APK.
- Firmware.
- Binary triage.

Sediakan skill khusus exploit development dan Pwntools jika dibutuhkan.

#### Web Security

Sediakan:

- OWASP testing checklist.
- Web vulnerability analysis.
- API security.
- Authentication testing.
- SQLi, XSS, SSRF, SSTI, XXE, dan kerentanan relevan lainnya.
- Bug bounty reporting.

#### Bug Bounty Reporter

Gunakan format laporan:

- Title.
- Summary.
- Description.
- Steps to Reproduce.
- Impact.
- Evidence.
- Remediation.

### Skill Discovery

Evaluasi dan integrasikan sistem pencarian skill seperti `find-skill` jika sesuai.

Tujuan:

- Menemukan skill berdasarkan task.
- Memeriksa metadata skill.
- Memuat skill sesuai kebutuhan.
- Menghindari pemuatan seluruh skill sekaligus.
- Menghindari skill duplikat atau tidak kompatibel.

Jangan memasang skill eksternal secara otomatis tanpa memeriksa sumber, isi, dan dependency-nya.

---

## 11. Evaluasi Optimasi Tambahan

Evaluasi teknologi berikut sebelum integrasi:

- Ponytail.
- Caveman.
- RTK.
- Headroom.
- Codebase Memory MCP.
- Find-skill.
- 9Router.
- OmniRoute.

Jangan mengintegrasikan semuanya hanya karena tercantum di daftar.

Untuk setiap teknologi:

1. Periksa repository dan dokumentasi resminya.
2. Pahami fungsi dan kebutuhan dependency.
3. Periksa kompatibilitas dengan T4n OS.
4. Ukur konsumsi resource.
5. Tentukan apakah fungsinya sudah tersedia di gh0st-Pi.
6. Evaluasi manfaat dan kompleksitas maintenance.
7. Integrasikan hanya jika benar-benar memberikan manfaat.

Hindari fitur yang tumpang tindih dan dependency yang tidak diperlukan.

---

## 12. Model LLM

Pertahankan model yang sudah direncanakan sebagai kandidat awal:

```text
unsloth/Qwen3-4B-GGUF
Qwen3-4B-Q4_K_M.gguf

unsloth/Qwen3-8B-GGUF
Qwen3-8B-Q4_K_M.gguf

unsloth/Qwen2.5-Coder-7B-Instruct-GGUF
Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf

unsloth/Qwen2.5-Coder-3B-Instruct-GGUF
Qwen2.5-Coder-3B-Instruct-Q4_K_M.gguf

bartowski/glm-4-9b-chat-abliterated-GGUF
glm-4-9b-chat-abliterated-Q4_K_M.gguf
```

Jangan menganggap semua model harus diunduh sekaligus.

Sediakan:

- Model registry.
- Download dan verifikasi.
- Konfigurasi model.
- Pemilihan model.
- Model metadata.
- Context configuration.
- Penghapusan model.
- Pemeriksaan file yang sudah tersedia.

Optimalkan penggunaan RAM dan context window.

Model lokal 4B–8B memiliki keterbatasan kapasitas. Karena itu:

- Jangan memuat seluruh MCP.
- Jangan memuat seluruh skill.
- Jangan memberikan context yang tidak relevan.
- Gunakan task decomposition jika diperlukan.
- Gunakan model yang sesuai dengan jenis pekerjaan.

---

## 13. Setup dan Uninstall

Pertahankan sistem setup modular berbasis POSIX Shell.

Audit dan rapikan modul:

```text
src/
├── common.sh
├── config.sh
├── preflight.sh
├── gpu.sh
├── deps.sh
├── llama.sh
├── models.sh
├── env.sh
├── uv.sh
├── service.sh
├── pi.sh
├── hexstrike.sh
├── finalize.sh
└── helpers.sh
```

### Setup

Pastikan:

- Preflight check.
- Dependency detection.
- GPU backend detection.
- Instalasi llama.cpp.
- Model management.
- Pi installation.
- HexStrike installation.
- OmniRoute opsional.
- MCP configuration.
- Browser dependency.
- runit service.
- Permission dan ownership.
- Validasi hasil instalasi.

### Uninstall

Pastikan:

- Menghapus komponen yang dikelola installer.
- Tidak menghapus file pengguna yang tidak dikelola installer.
- Mendukung opsi mempertahankan model.
- Mendukung opsi mempertahankan data.
- Menghapus service dan user sistem jika memang dibuat oleh installer.
- Membersihkan konfigurasi yang dibuat installer.
- Memiliki dry-run jika memungkinkan.
- Memiliki laporan komponen yang berhasil dan gagal dihapus.

Jangan menghapus dependency sistem secara membabi buta.

Setup dan uninstall harus saling konsisten.

---

## 13A. One-Line Installer

Buat gh0st-Pi dapat diinstal langsung dari terminal menggunakan metode One-Line Installer, tanpa mengharuskan pengguna melakukan `git clone` repository terlebih dahulu.

### URL instalasi

Sediakan dua metode instalasi:

**Menggunakan curl:**

```bash
curl -fsSL https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh | bash
```

**Menggunakan wget:**

```bash
wget -qO- https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh | bash
```

Kedua metode harus menjalankan proses instalasi yang sama dan menghasilkan konfigurasi yang konsisten.

### Persyaratan implementasi

1. Pastikan `setup.sh` dapat dijalankan dari remote URL tanpa mengharuskan working directory berada di repository.
2. Jangan mengandalkan path relatif terhadap current working directory pengguna.
3. Tentukan lokasi instalasi dan direktori kerja secara eksplisit.
4. Pastikan semua modul `src/` dan file yang dibutuhkan dapat diakses ketika installer dijalankan dari remote.
5. Jika `setup.sh` membutuhkan file lain dari repository, unduh seluruh file yang diperlukan ke temporary working directory terlebih dahulu.
6. Gunakan branch atau tag release yang konsisten. Sediakan opsi versi agar pengguna tidak selalu bergantung pada branch `main`.
7. Validasi hasil download sebelum menjalankan tahapan instalasi.
8. Pastikan proses download gagal dengan exit code yang benar jika koneksi terputus atau file tidak tersedia.
9. Gunakan `trap` untuk membersihkan temporary directory dan menangani kegagalan.
10. Jangan meninggalkan file sementara atau proses instalasi yang tidak selesai.
11. Pertahankan kompatibilitas POSIX Shell dan T4n OS / Void Linux.
12. Pastikan installer dapat mendeteksi apakah `curl` atau `wget` tersedia dan menggunakan downloader yang sesuai.
13. Jangan menjalankan perintah privileged secara otomatis tanpa kebutuhan. Minta privilege hanya untuk operasi yang memang memerlukannya.
14. Jangan meminta pengguna menonaktifkan verifikasi TLS atau mekanisme keamanan lainnya.

### Keamanan

- Jelaskan bahwa menjalankan script langsung dari internet berarti mempercayai isi script tersebut.
- Sediakan metode alternatif untuk mengunduh script, memeriksa isinya, kemudian menjalankannya secara manual.
- Sediakan verifikasi checksum atau signature untuk release jika memungkinkan.
- Jangan menyimpan credential atau API key di dalam script installer.
- Jangan mengeksekusi file hasil download jika validasi integritas yang diwajibkan gagal.

### Pengalaman pengguna

Sediakan output yang jelas untuk setiap tahapan:

- Memeriksa sistem.
- Mengunduh installer.
- Memvalidasi file.
- Memeriksa dependency.
- Memasang komponen.
- Mengonfigurasi service.
- Menyelesaikan instalasi.

Tampilkan pesan error yang menjelaskan penyebab dan langkah perbaikannya.

### Testing wajib

Uji skenario berikut:

1. Instalasi menggunakan curl.
2. Instalasi menggunakan wget.
3. Instalasi dari direktori kerja yang berbeda.
4. Instalasi pada sistem yang belum memiliki dependency.
5. Download gagal atau koneksi terputus.
6. File modul tidak tersedia.
7. Permission tidak mencukupi.
8. Instalasi ulang.
9. Cleanup setelah instalasi gagal.
10. Kompatibilitas dengan instalasi manual yang sudah tersedia.

One-Line Installer dan instalasi manual harus menggunakan implementasi setup yang sama. Jangan membuat dua mekanisme instalasi dengan business logic berbeda.

---

## 14. CLI

Pertahankan CLI utama:

```text
gh0st-ai
gh0st-hexstrike
```

Gunakan satu entry point utama untuk manajemen ekosistem.

Kelompokkan perintah berdasarkan fungsi:

```text
gh0st-ai status
gh0st-ai doctor
gh0st-ai config
gh0st-ai model
gh0st-ai routing
gh0st-ai provider
gh0st-ai mcp
gh0st-ai browser
gh0st-ai service
gh0st-ai logs
```

Jadikan CLI sebagai antarmuka manajemen, bukan tempat menumpuk seluruh business logic.

Pisahkan implementasi perintah dari modul inti.

Pastikan setiap perintah memiliki:

- Help.
- Validasi argumen.
- Error handling.
- Exit code yang konsisten.
- Output yang mudah dibaca.

---

## 15. Dokumentasi

Seluruh dokumentasi proyek utama harus terpusat di `docs/`.

Minimal:

```text
docs/
├── architecture/
│   ├── overview.md
│   ├── components.md
│   └── data-flow.md
├── installation/
│   ├── requirements.md
│   └── installation.md
├── configuration/
│   ├── models.md
│   ├── providers.md
│   ├── routing.md
│   └── mcp.md
├── integrations/
│   ├── pi.md
│   ├── hexstrike.md
│   ├── browser.md
│   └── omn​​iroute.md
├── development/
│   ├── structure.md
│   ├── contributing.md
│   └── coding-standards.md
├── testing/
│   └── testing.md
└── troubleshooting/
    └── common-issues.md
```

Nama file dan folder boleh disesuaikan dengan struktur final.

Dokumentasi harus mencerminkan implementasi sebenarnya. Jangan menulis dokumentasi untuk fitur yang belum tersedia seolah-olah fitur tersebut sudah selesai.

---

## 16. Testing dan Quality Assurance

Semua perubahan harus disertai pengujian.

### Shell

- ShellCheck.
- Syntax validation.
- Setup test.
- Uninstall test.
- Error handling.
- Idempotency jika memungkinkan.

### Python

- Pytest.
- Unit tests.
- Integration tests.
- Mock untuk dependency eksternal.
- Type checking jika sesuai.

### Integrasi

Uji alur end-to-end:

1. Pi ke llama.cpp.
2. Pi ke OmniRoute.
3. gh0st-Pi Router ke local tier.
4. gh0st-Pi Router ke cloud tier.
5. Same-tier fallback.
6. Local-only policy.
7. Pi ke HexStrike MCP.
8. Pi ke MCP server lain.
9. Agent ke Browser Automation.
10. Browser Automation ke Firefox dan GeckoDriver.
11. MCP Controller ke server yang dikelola.
12. Setup dan uninstall.

### Routing tests

Wajib membuktikan:

- Local diprioritaskan ketika memenuhi kebutuhan task.
- Cloud dipilih hanya ketika kebijakan mengizinkan.
- Local fallback hanya ke local.
- Cloud fallback hanya ke cloud.
- Local tidak berpindah ke cloud secara diam-diam.
- Cloud tidak berpindah ke local secara diam-diam.
- Local-only tidak mengirim request ke cloud.
- Provider yang tidak tersedia menghasilkan error yang jelas.

Jangan menyatakan implementasi selesai jika hanya berhasil pada unit test tetapi gagal pada integrasi nyata.

---

## 17. Keamanan dan Reliability

Prioritaskan:

- Least privilege.
- Credential protection.
- Safe process management.
- Secure configuration.
- Input validation.
- Scope enforcement.
- Resource cleanup.
- Timeout dan retry.
- Structured logging.
- Error isolation.

Untuk runit:

- Jalankan service dengan user khusus jika dibutuhkan.
- Hindari menjalankan service AI sebagai root.
- Atur permission direktori dan file dengan benar.
- Pastikan proses dapat dihentikan dengan bersih.
- Jangan meninggalkan proses yatim.

Jangan menyimpan API key dalam repository.

Jangan mencetak credential ke terminal atau log.

---

## 18. Tahapan Implementasi

Kerjakan secara bertahap.

### Phase 1 — Audit

- Audit seluruh repository.
- Petakan struktur dan dependency.
- Identifikasi bug dan integrasi yang belum bekerja.
- Buat rencana refactoring.

### Phase 2 — Foundation

- Rapikan konfigurasi.
- Rapikan CLI.
- Rapikan setup dan uninstall.
- Bangun shared core yang diperlukan.

### Phase 3 — AI Routing

- Implementasikan shared Task Router.
- Implementasikan local dan cloud tier.
- Evaluasi dan integrasikan OmniRoute secara opsional.
- Implementasikan same-tier fallback.
- Tambahkan routing tests.

### Phase 4 — Pi Integration

- Integrasikan Pi dengan routing.
- Pertahankan direct-local sebagai jalur alternatif.
- Integrasikan MCP dan skill discovery.

### Phase 5 — HexStrike Integration

- Hubungkan HexStrike dengan shared core.
- Hubungkan agent dengan routing.
- Rapikan adapter dan tool registry.
- Pastikan MCP benar-benar berfungsi.

### Phase 6 — Browser Automation

- Bangun Browser Automation modular.
- Integrasikan Selenium, Firefox, dan GeckoDriver.
- Hubungkan ke agent yang membutuhkan.

### Phase 7 — MCP Management

- Bangun MCP registry dan controller.
- Implementasikan lifecycle dan health check.
- Integrasikan dengan Pi.

### Phase 8 — Skills dan Optimasi

- Implementasikan skill yang relevan.
- Evaluasi find-skill dan optimasi lainnya.
- Ukur penggunaan resource.

### Phase 9 — Testing dan Dokumentasi

- Jalankan seluruh test.
- Perbaiki regression.
- Lengkapi dokumentasi.
- Verifikasi instalasi dan uninstall pada T4n OS.

Jangan melompati tahapan yang memiliki dependency terhadap tahap sebelumnya.

---

## 19. Aturan Penting Selama Pengembangan

1. Jangan mengubah root proyek menjadi `hexstrike-ai`.
2. Root utama selalu `gh0st-pi`.
3. Jangan membuat sistem routing duplikat.
4. Jangan membuat MCP Controller terpisah untuk masing-masing komponen.
5. Jangan membuat Browser Automation terpisah di setiap agent.
6. Jangan memaksa OmniRoute menjadi dependency wajib.
7. Jangan melakukan fallback lintas tier secara diam-diam.
8. Jangan menjalankan semua MCP server sekaligus.
9. Jangan mengunduh semua model secara otomatis.
10. Jangan menambahkan dependency tanpa alasan.
11. Jangan menghapus implementasi yang masih berfungsi tanpa evaluasi.
12. Jangan membuat file placeholder hanya agar struktur terlihat lengkap.
13. Jangan mengklaim fitur selesai sebelum diuji.
14. Jangan mengabaikan kompatibilitas T4n OS / Void Linux.
15. Jangan menulis dokumentasi yang tidak sesuai dengan implementasi.
16. Jangan mengubah banyak komponen sekaligus tanpa pengujian.
17. Pertahankan backward compatibility jika memungkinkan.
18. Semua integrasi harus memiliki error handling dan mekanisme fallback yang jelas.

---

## 20. Hasil Akhir yang Diharapkan

gh0st-Pi harus menjadi satu ekosistem AI Agent yang:

- Ringan dan efisien.
- Berjalan native di T4n OS / Void Linux.
- Menggunakan Pi sebagai antarmuka utama.
- Mendukung inferensi lokal melalui llama.cpp.
- Mendukung model cloud melalui gateway opsional.
- Memiliki automatic routing dengan local priority.
- Menggunakan same-tier fallback.
- Memiliki shared Task Router.
- Mengintegrasikan HexStrike AI secara nyata.
- Memiliki Browser Automation berbasis Selenium, Firefox, dan GeckoDriver.
- Memiliki MCP Controller terpusat.
- Memiliki skill discovery dan lazy loading.
- Mendukung workflow coding, reverse engineering, vulnerability research, web security, dan bug bounty.
- Memiliki setup dan uninstall yang aman.
- Memiliki dokumentasi dan testing yang terorganisasi.
- Tidak memiliki komponen yang hanya terlihat terintegrasi tetapi sebenarnya berjalan sendiri-sendiri.

**Prioritas utama bukan banyaknya fitur, melainkan integrasi yang benar, arsitektur yang konsisten, resource yang efisien, keamanan, dan kemudahan maintenance.**

Mulai dari audit repository, laporkan temuan, susun rencana implementasi, lalu kerjakan secara bertahap. Jangan langsung mengubah seluruh proyek tanpa memahami implementasi yang sudah ada.