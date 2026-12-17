# Alur Data

## 1. Request inferensi

1. Pemanggil (Pi, CLI, agent) membuat request ke shared Task Router
   (`integrations.routing.TaskRouter`) atau langsung ke llama.cpp lewat
   `pi-llama-cpp` untuk jalur lokal langsung.
2. Router menentukan kategori task dari keyword/opsi.
3. Router mengambil capability dan kebutuhan context dari
   `config/routing/routing.yaml` dan `config/ai/models.yaml`.
4. Router memeriksa kebijakan privasi (`local-only`, `local_only_categories`,
   `tier` eksplisit).
5. Router memilih tier:
   - `local` bila ada model lokal yang memenuhi dan tier local aktif;
   - `cloud` hanya bila local tidak memenuhi dan cloud aktif/diizinkan;
   - error jelas bila tidak ada tier yang memenuhi.
6. Router mencoba provider dalam tier terpilih sesuai `transport`:
   - `direct` (lokal): llama.cpp di `GH0ST_LOCAL_ENDPOINT` (default
     `http://127.0.0.1:8080/v1`);
   - `omniroute`: OmniRoute profile local/cloud di
     `GH0ST_OMNIROUTE_ENDPOINT` (default `http://127.0.0.1:20128/v1`).
7. Provider dicek via `GET /models`; model dipilih sesuai capability/context
   atau model yang diminta.
8. `POST /chat/completions` dikirim dengan timeout dan retry per provider.
9. Bila gagal, provider berikutnya dicoba hanya di tier yang sama.
10. Keberhasilan/kegagalan dicatat ke `router-usage.jsonl` tanpa secret.

> Catatan: `pi-llama-cpp` adalah jalur langsung Pi ke llama.cpp. Router
> gateway (`transport: omniroute`) dan jalur direct tidak dipakai bersamaan
> untuk request yang sama; transport dipilih di konfigurasi tier.

## 2. Integrasi Pi

```text
pi
 ├─ model routing -> http://127.0.0.1:8090/v1 (provider gh0st-router, default)
 │                    └─ service runit gh0st-router -> shared Task Router
 ├─ model lokal direct -> http://127.0.0.1:8080/v1 (pi-llama-cpp, alternatif)
 ├─ MCP         -> ~/.pi/agent/mcp.json
 │                   └─ hexstrike (stdio) -> hexstrike_mcp_modular.py
 │                                             └─ HTTP -> 127.0.0.1:8888
 └─ skills      -> ~/.pi/agent/skills/gh0st-pi/*/SKILL.md
```

`gh0st-ai mcp sync` menambahkan atau menghapus entri MCP di Pi. `setup.sh`
menjalankan sinkronisasi ini setelah HexStrike dan Pi dipasang (dapat
dinonaktifkan dengan `GH0ST_SYNC_PI_MCP=0`). `setup.sh` juga memasang service
`gh0st-router` dan mendaftarkan provider `gh0st-router` di Pi melalui
`gh0st-ai routing pi-sync` (dapat dinonaktifkan dengan
`GH0ST_SYNC_PI_ROUTING=0`).

## 3. HexStrike

```text
MCP client (Pi) -> hexstrike_mcp_modular.py -> HTTP ->
  bin/hexstrike_local.py (127.0.0.1:8888) -> create_app()
    -> api.routes -> core.bootstrap -> modules/agents
        -> core.engine -> integrations/<tool> -> tool eksternal
        -> modules/browser_automation -> integrations/browser -> Firefox + GeckoDriver
```

Semua target diperiksa oleh `core.scope.ScopeEnforcer`. Aksi aktif/sensitif
memerlukan approval token (`HEXSTRIKE_APPROVAL_TOKEN`).

## 4. Installer dan runtime

- `setup.sh` menulis state ke `$GH0ST_ROOT/.gh0st-pi-state`.
- Runtime Python disalin ke `$GH0ST_ROOT/app` (root-owned).
- State runtime user (log routing, PID/log MCP) ada di `$GH0ST_ROOT/state`
  (milik user biasa).
- CLI membaca path dari template yang diisi `setup.sh`; path dapat dioverride
  lewat environment (`GH0ST_ROOT`, `HEX_DIR`, `HEX_PORT`, `SV`, dll).
