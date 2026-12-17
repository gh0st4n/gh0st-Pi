# Arsitektur gh0st-Pi

gh0st-Pi adalah satu ekosistem lokal dengan Pi Coding Agent sebagai antarmuka
utama. Semua komponen memakai konfigurasi routing, registry model, dan
registry MCP yang sama.

```text
                         Pi Coding Agent
                      |          |         |
                 pi-llama-cpp    |    MCP (bawaan Pi)
                      |          |         |
                      v          v         v
              llama.cpp   gh0st-Pi Task  HexStrike MCP / server lain
              (127.0.0.1)    Router     (hanya yang enabled)
                               |
                    +----------+----------+
                    |                     |
                Local tier            Cloud tier
                    |                     |
              direct: llama.cpp     OmniRoute Cloud (opsional)
              atau OmniRoute Local  (atau provider OpenAI-compatible)
                    |                     |
                GAGAL -> provider        GAGAL -> provider
                lokal lain               cloud lain
                    |                     |
                 lapor gagal           lapor gagal
                 (tidak ke cloud)      (tidak ke local)
```

## Prinsip

- **Local-first**: model lokal dipakai selama memenuhi kebutuhan capability
  dan context task.
- **Same-tier fallback**: kegagalan lokal hanya dicoba ke provider lokal lain;
  kegagalan cloud hanya ke provider cloud lain. Router tidak pernah berpindah
  tier secara diam-diam.
- **Cloud opsional**: OmniRoute bukan dependency wajib. Tanpa OmniRoute,
  inferensi lokal tetap berjalan langsung lewat llama.cpp.
- **Tidak ada jalur ganda**: satu request memakai satu transport per tier
  (`direct` atau `omniroute`) yang dipilih di `config/routing/routing.yaml`.
- **MCP bukan gateway**: MCP untuk tool eksternal; routing untuk inferensi LLM.
- **Lazy**: hanya MCP enabled yang disinkronkan ke Pi; hanya model yang diminta
  yang diunduh.

## Batas subsistem

| Subsistem | Lokasi | Tanggung jawab |
|---|---|---|
| Installer | `setup.sh`, `uninstall.sh`, `src/` | Provisioning Void/T4n OS, runit, llama, Pi, HexStrike, browser deps |
| CLI | `bin/gh0st-ai` | Layanan llama, diagnostik, routing, MCP, skills, browser, logs |
| Task Router | `integrations/routing/` | Klasifikasi task, pemilihan tier, fallback same-tier, logging |
| MCP Controller | `integrations/mcp/` | Registry, override, lifecycle, health, sinkronisasi Pi |
| Konfigurasi | `config/` | Policy routing, model registry, MCP registry |
| HexStrike | `hexstrike-ai/` | Platform modular keamanan: agent, modul, browser automation, API, MCP |
| Skills | `skills/*/SKILL.md` + `integrations/skills.py` | Panduan kerja ringkas yang dimuat Pi saat relevan; validasi/ukur/cari lokal |
| Dokumentasi | `docs/` | Dokumentasi proyek utama (link lokal diuji otomatis) |
| Test utama | `tests/` | Unit/integration test router, MCP, pi, skills, installer, docs |
| Test HexStrike | `hexstrike-ai/tests/` | Test subsistem HexStrike |

Detail komponen: `docs/architecture/components.md`.
Alur data: `docs/architecture/data-flow.md`.
