# Testing

## Test proyek utama (`tests/`)

```sh
# butuh PyYAML (di sistem: python3-yaml; untuk dev: venv HexStrike punya PyYAML)
python3 -m unittest discover -s tests -t .
# atau:
hexstrike-ai/.venv/bin/python -m unittest discover -s tests -t .
```

Cakupan saat ini:

- `tests/unit/test_routing_config.py`: validasi policy dan model registry,
  penolakan `fallback.policy` lintas tier, kategori local-only, transport,
  ekspansi env, 12 kategori wajib, penolakan endpoint gateway non-localhost.
- `tests/unit/test_task_router.py`: prioritas lokal, kegagalan lokal tidak
  pindah ke cloud, same-tier fallback lokal dan cloud, local-only tidak
  menghubungi cloud, tier cloud disabled, provider tidak tersedia, retry hanya
  untuk error transient, deteksi data sensitif, log tanpa secret, klasifikasi
  kategori.
- `tests/unit/test_mcp.py`: registry/placeholder, override enable/disable
  persisten, server tidak dikenal, sync Pi dengan fake `pi`, skip perintah
  hilang, lifecycle start/status/stop, test command/health.
- `tests/integration/test_routing_end_to_end.py`: alur router dengan fake
  server OpenAI-compatible lokal.
- `tests/unit/test_router_server.py`: endpoint HTTP router `/health`,
  `/v1/models`, `/v1/chat/completions` (local priority, local-only, data
  sensitif, streaming SSE, tool call pass-through, error jelas, bind remote).
- `tests/unit/test_pi_integration.py`: merge `models.json`/`settings.json` Pi,
  virtual model `gh0st-auto/local/cloud`, `--keep-default`, hapus hanya
  entri `gh0st-router`.
- `tests/unit/test_skills.py`: validasi metadata dan batas ukuran skill,
  deteksi `description` tanpa kutip berisi `": "`, deteksi name duplikat,
  parser frontmatter, pencarian skill lokal untuk beberapa jenis tugas, dan
  pemuatan satu skill saja.
- `tests/unit/test_installer.py`: `sh -n` semua script, `setup.sh --help`,
  penolakan opsi tidak dikenal, `uninstall.sh --help`, bootstrap one-line
  (arsip lokal, piped, checksum, modul hilang).
- `tests/unit/test_docs.py`: semua dokumen wajib ada, semua link markdown lokal
  valid, daftar skill terdokumentasi, dan script tanpa CRLF.

Fake provider ada di `tests/support.py`; tidak memerlukan internet atau model
nyata.

## Test HexStrike (`hexstrike-ai/tests/`)

```sh
cd hexstrike-ai
.venv/bin/python -m pytest
```

Test ini mencakup agent, modul browser automation (fake WebDriver), scope,
approval, API, MCP tool registration, parser, dan adapter. Sebagian test
memerlukan tool eksternal (Ghidra/angr/pwntools) dan di-skip bila tidak ada.

## Pemeriksaan shell

```sh
for f in setup.sh uninstall.sh src/*.sh bin/gh0st-ai bin/gh0st-hexstrike; do
  sh -n "$f" || exit 1
done
```

`shellcheck -s sh` bila terpasang.

## Hasil verifikasi terakhir

Diuji di mesin pengembangan T4n OS (`ID=t4n`, `ID_LIKE=void`), Desember 2026:

| Pemeriksaan | Hasil |
|---|---|
| `python -m unittest discover -s tests -t .` | 98 test lulus |
| `cd hexstrike-ai && .venv/bin/python -m pytest` | lulus; 5 test live browser di-skip (GeckoDriver tidak terpasang) |
| `sh -n` semua script (`setup.sh`, `uninstall.sh`, `src/*.sh`, `bin/*`) | lulus |
| `sh setup.sh gpu-check` | lulus (laporan GPU Intel, rekomendasi backend) |
| `sh setup.sh --help` / `sh uninstall.sh --help` | lulus, exit 0 tanpa root |
| `sh uninstall.sh --dry-run` dengan state file di root sementara dalam `unshare -r` | exit 0, tidak menghapus state/model; guard root kustom tanpa state dan path berbahaya menolak |
| Loader Pi 1.5.2 (`loadSkillsFromDir`) pada `skills/` | 6 skill terbaca, 0 diagnostic |
| `gh0st-ai skills check` | 6 skill OK, 0 error/warning, 432 baris, ~4038 token |

Belum diverifikasi: instalasi penuh `setup.sh` (butuh root dan mengubah
sistem), unduhan model nyata, service runit aktif, browser nyata dengan
GeckoDriver, koneksi OmniRoute, dan sesi Pi dengan model lokal. Daftar
lengkap item beserta langkah dan kriteria lulusnya ada di
[verification.md](verification.md).

## Test manual yang disarankan di mesin target

1. One-line installer via curl dan wget, termasuk dari direktori kerja lain.
2. `--ref` tag/branch dan `GH0ST_TARBALL_SHA256` benar/salah.
3. Instalasi ulang (idempoten) dan `uninstall.sh --dry-run`.
4. `gh0st-ai doctor`, `gh0st-ai routing explain/test`, `gh0st-ai mcp test hexstrike`.
5. `pi mcp list` setelah `setup.sh` / `gh0st-ai mcp sync`.
6. `gh0st-ai routing serve` + `pi --print` dengan model nyata (atau provider
   palsu) untuk memastikan Pi memakai service `gh0st-router`.
7. Browser agent dengan Firefox + GeckoDriver nyata (membuka halaman lokal).
8. `gh0st-ai skills list|check|match|show` dan pastikan skill terbaca di sesi
   `pi` setelah `setup.sh` menyalinnya ke `~/.pi/agent/skills/gh0st-pi/`.
9. `sudo sh uninstall.sh --dry-run` pada instalasi nyata, lalu `--keep-models`.
