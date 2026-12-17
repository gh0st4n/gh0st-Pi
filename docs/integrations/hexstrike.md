# Integrasi HexStrike AI

HexStrike adalah subsistem security research di dalam `hexstrike-ai/` dengan
arsitektur modular: `agents/`, `api/`, `config/`, `core/`, `integrations/`,
`mcp_layer/`, `modules/`, `services/`, `tests/`.

## Instalasi oleh setup.sh

- Bila `hexstrike-ai/` ada di repo (instalasi manual dari repo atau one-line),
  source modular lokal disalin ke `$HEX_DIR` (default
  `/opt/gh0st-pi/tools/hexstrike-ai`), tanpa `.venv`, `.pytest_cache`, `data`.
- Jika tidak ada source lokal, installer clone upstream `REPO_HEX` pada commit
  terkunci `HEX_REF`.
- Venv dibuat di `$HEX_ENV/bin/python` (default
  `$HEX_DIR/hexstrike-env`) dan `requirements.txt` dipasang sebagai user biasa.
- Peluncur aman dipasang: `bin/hexstrike_local.py` dan `gh0st-hexstrike`.
  Peluncur mengekspor `GH0ST_ROUTER_ENDPOINT` (default
  `http://127.0.0.1:$ROUTER_PORT/v1`) untuk analisis AI opsional.

## Menjalankan

```sh
gh0st-hexstrike                # bind 127.0.0.1:8888, debug off
gh0st-ai mcp start hexstrike   # alternatif dengan PID/log terkelola
gh0st-ai mcp test hexstrike
curl http://127.0.0.1:8888/health
```

Jangan menjalankan `hexstrike_server.py` atau `python -m api.app` langsung
tanpa peluncur; peluncur memaksa host `127.0.0.1`.

Peluncur mendukung layout modular (`api/app.py` atau
`hexstrike/api/app.py` dengan `create_app()`) dan fallback legacy
(`hexstrike_server.py` dengan objek `app`). Set `GH0ST_HEX_LEGACY=1` untuk
memaksa legacy.

## MCP

Server MCP modular (`hexstrike_mcp_modular.py`) adalah klien tipis ke API:
`gh0st_ai` → tool/agent `hexstrike` di API. Registry gh0st-Pi mengatur Pi
agar memanggil:

```text
{HEX_ENV}/bin/python {HEX_DIR}/hexstrike_mcp_modular.py --server http://127.0.0.1:8888
```

`config/mcp/servers.yaml` meneruskan `GH0ST_ROUTER_ENDPOINT` ke server MCP
(`pi.env`), sehingga tool `run_security_agent(..., ai=true)` memakai router
bersama.

Tool MCP: `hexstrike_health`, `hexstrike_tools`, `run_security_agent`,
`analyze_binary`, `assess_web_target`, `assess_api_target`,
`run_bug_bounty_workflow`, `browser_control`, `get_security_run`,
`generate_security_report`.

Token opsional: `HEXSTRIKE_API_TOKEN` (Bearer API) dan
`HEXSTRIKE_APPROVAL_TOKEN` (aksi sensitif). Keduanya dibaca dari environment.

Alur MCP diuji end-to-end pada test: FastMCP → `PlatformClient` → HTTP API
lokal (health, info, run agent, ambil run).

## Shared Task Router

HexStrike **tidak** punya task router sendiri. Analisis AI opsional memakai
shared Task Router gh0st-Pi lewat endpoint OpenAI-compatible lokal
`gh0st-router` (`http://127.0.0.1:8090/v1`, ubah lewat
`GH0ST_ROUTER_ENDPOINT` atau `GH0ST_ROUTER_PORT`).

Aktifkan per run dengan opsi `ai`:

```json
{"options": {"ai": true}}
```

atau lewat MCP `run_security_agent(..., ai=true)`. Contoh opsi lanjutan:
`{"ai": {"local_only": true, "max_tokens": 256, "timeout": 30}}`.

- `ai=true` → virtual model `gh0st-auto`: router memilih tier (local priority,
  same-tier fallback) dan provider.
- `ai.local_only=true` → virtual model `gh0st-local`: router menolak tier cloud.
- Agent mengirim field `category` agar klasifikasi task tepat:
  recon → `reconnaissance`, web_security/bug_bounty → `web_security`,
  api_security → `api_security`, browser → `browser_automation`,
  reverse_engineering/exploit_research → `reverse_engineering`,
  vulnerability_research → `vulnerability_research`, report → `general_chat`.
- Endpoint non-localhost ditolak kecuali `GH0ST_ALLOW_REMOTE_ROUTER=1`.
- Bila router mati, agent tetap selesai: `data.ai_analysis` berisi
  `{"available": false, "error": "..."}` dan catatan masuk ke context; tidak ada
  fallback diam-diam ke tier lain.
- Data sensitif terdeteksi router → request dikunci ke lokal; cloud eksplisit
  ditolak.

## Scope dan approval

- `core/scope.py` membatasi target sesuai `config/scope.yaml` atau
  `HEXSTRIKE_SCOPE_FILE`, dengan mode `local`, `allowlist`, `open`.
- Aksi aktif/berbahaya memerlukan approval token.
- Tool yang tidak terpasang dilaporkan per tool; platform tetap berjalan.

## Agent dan modul

Agent: `recon`, `web_security`, `api_security`, `browser`, `bug_bounty`,
`reverse_engineering`, `exploit_research`, `vulnerability_research`, `report`.
Semua memakai `core`, `config`, `scope`, registry, logging, browser automation,
dan routing bersama.

- `recon` dengan opsi `{"subdomains": true}` memakai adapter `subfinder`
  (pasif) untuk enumerasi subdomain.
- `web_security` dengan opsi `{"active": true, "ffuf": true}` (butuh approval)
  memakai adapter `ffuf` untuk path discovery.

## Adapter tool

Adapter ada di `hexstrike-ai/integrations/`: `nmap`, `nuclei`, `ffuf`,
`subfinder`, `gdb`, `ghidra`, `radare2`, `pwntools`, `angr`, serta binutils
(`strings`, `objdump`, `binwalk`, `checksec`).

Evaluasi: `sqlmap`, Burp Suite, dan Caido belum diintegrasikan. `sqlmap` butuh
desain approval/scope khusus untuk aktivitas eksploitasi; Burp/Caido butuh
produk upstream dan MCP server-nya sendiri. Tool yang tidak terpasang
menghasilkan pesan jelas (`ToolUnavailable`/`skipped_tools`) dan tidak membuat
platform gagal.

## API dan test

```sh
cd hexstrike-ai
.venv/bin/python -m api.app --host 127.0.0.1 --port 8888
.venv/bin/python -m pytest
```

Lihat `hexstrike-ai/docs/` untuk dokumentasi internal subsistem ini.
