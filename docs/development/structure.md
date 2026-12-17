# Struktur Proyek

```text
gh0st-pi/
├── bin/
│   ├── gh0st-ai              CLI utama (template path)
│   ├── gh0st-hexstrike       peluncur HexStrike aman
│   └── hexstrike_local.py    bind 127.0.0.1, modular/legacy loader
├── config/
│   ├── ai/models.yaml        registry model lokal + cloud
│   ├── routing/routing.yaml  policy routing + provider
│   └── mcp/servers.yaml      registry MCP
├── docs/                     dokumentasi proyek utama
│   ├── architecture/
│   ├── installation/
│   ├── configuration/
│   ├── integrations/
│   ├── development/
│   ├── testing/
│   └── troubleshooting/
├── integrations/
│   ├── common.py             path, state, YAML, JSONL helper
│   ├── diagnostics.py        diagnostik read-only (llama, HexStrike, browser, Pi)
│   ├── routing/              shared Task Router
│   ├── mcp/                  registry + controller MCP
│   ├── skills.py             validasi, ukuran, dan pencarian skill lokal
│   └── cli/                  perintah manajemen Python
├── scripts/
│   ├── routing/task_router.py entry point tipis
│   └── mcp/controller.py      entry point tipis
├── skills/*/SKILL.md         skill Pi
├── src/                      modul installer POSIX
├── tests/
│   ├── unit/
│   ├── integration/
│   └── support.py            fake provider / config helper
├── hexstrike-ai/             subsistem HexStrike modular
├── setup.sh                  installer + bootstrap one-line
├── uninstall.sh              uninstaller modular
├── README.md
└── LICENSE
```

Catatan:

- Konfigurasi tertentu milik subsistem HexStrike tetap di
  `hexstrike-ai/config/` (`agents.yaml`, `browser.yaml`, `scope.yaml`,
  `tools.yaml`) agar tidak terjadi duplikasi; root `config/` berisi policy
  bersama yang dipakai lintas komponen.
- `APP_DIR` hasil instalasi (`/opt/gh0st-pi/app`) berisi salinan read-only
  `config/`, `integrations/`, `skills/`.
- State runtime user di `$GH0ST_ROOT/state`.
