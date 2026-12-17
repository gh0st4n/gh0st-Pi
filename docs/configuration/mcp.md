# MCP

MCP adalah sistem terpisah dari gateway LLM. MCP menyediakan tool/kemampuan
eksternal; OmniRoute/llama.cpp adalah gateway inferensi.

## Registry

`config/mcp/servers.yaml` berisi server yang dievaluasi:

| Server | Default | Keterangan |
|---|---|---|
| `hexstrike` | enabled | MCP stdio ke API HexStrike modular (`hexstrike_mcp_modular.py`) |
| `browser` | disabled | Browser automation diekspos lewat HexStrike (`browser_control`) |
| `ghidra`, `ida`, `gdb`, `burp`, `caido`, `clangd`, `pyright`, `git`, `codebase-memory` | disabled | opsional, hanya diaktifkan setelah dependensi diverifikasi; `ida` hanya catatan (butuh IDA Pro) |

Placeholder `{GH0ST_ROOT}`, `{GH0ST_STATE}`, `{HEX_DIR}`, `{HEX_ENV}`,
`{HEX_PORT}`, `{ROUTER_PORT}`, `{BIN_DIR}`, `{HOME}` diisi dari state installer.
Key yang tidak dikenal pada server, blok `pi`, atau blok `service` ditolak
saat load. Server `kind: note` tidak bisa di-enable; pakai server yang punya
blok `pi`.

Override enable/disable disimpan di `~/.config/gh0st-pi/mcp-state.json`
(mode 600), bukan dengan mengedit config root-owned di `/opt`.

## Perintah

```sh
gh0st-ai mcp list
gh0st-ai mcp status
gh0st-ai mcp enable hexstrike
gh0st-ai mcp disable hexstrike
gh0st-ai mcp start hexstrike
gh0st-ai mcp stop hexstrike
gh0st-ai mcp restart hexstrike
gh0st-ai mcp logs hexstrike
gh0st-ai mcp test hexstrike
gh0st-ai mcp sync
```

- `start/stop/restart` memakai blok `service` di registry (PID file dan log di
  `$GH0ST_ROOT/state/mcp`). PID diverifikasi terhadap cmdline sebelum dihentikan.
  Jika health check gagal setelah `start_timeout`, proses dimatikan dan PID
  file dibersihkan (tidak ada proses yatim).
- `test` memeriksa perintah/file MCP stdio dan health endpoint bila ada.
- `sync` memanggil `pi mcp add/remove` untuk server enabled. Hanya nama yang
  dicatat sebagai `managed` yang dihapus saat disable.

## Lazy loading

- Tidak ada MCP server yang dijalankan otomatis saat boot atau saat import.
- Server stdio dimulai oleh Pi saat dipakai.
- `exposure: deferred` dipakai untuk mengurangi tool schema di context model.
- API HexStrike berjalan on-demand lewat `gh0st-ai mcp start hexstrike`
  (atau `gh0st-hexstrike`).

## Pi

Pi >= 1.5 memiliki MCP bawaan dan membaca `~/.pi/agent/mcp.json`. `setup.sh`
menjalankan `gh0st-ai mcp sync` setelah instalasi. Jika Pi belum ada atau sync
gagal, perintah dapat dijalankan manual sebagai user biasa.

## Keamanan

- HexStrike API hanya bind `127.0.0.1` lewat peluncur `gh0st-hexstrike`.
- Token API/approval dibaca dari environment (`HEXSTRIKE_API_TOKEN`,
  `HEXSTRIKE_APPROVAL_TOKEN`), tidak ditulis ke config.
- Jangan mengaktifkan server MCP yang belum diverifikasi sumbernya.
