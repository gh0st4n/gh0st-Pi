# Instalasi

## One-line installer

```sh
curl -fsSL https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh | sh
```

atau:

```sh
wget -qO- https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh | sh
```

Opsi versi dan integritas:

```sh
# branch atau tag
curl -fsSL https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh \
  | sh -s -- --ref v1.0.0

# pin checksum arsip repository (disarankan untuk rilis)
curl -fsSL https://raw.githubusercontent.com/gh0st4n/gh0st-Pi/main/setup.sh \
  | GH0ST_REF=main GH0ST_TARBALL_SHA256=<sha256> sh
```

Cara kerja bootstrap di `setup.sh`:

1. `setup.sh` mendeteksi bahwa `src/` tidak ada di sampingnya.
2. Memilih `curl` atau `wget`, mengunduh arsip repository (`GH0ST_REPO_SLUG`,
   `GH0ST_REF`, `GH0ST_REF_KIND`, atau `GH0ST_SOURCE_URL`) ke direktori
   sementara dengan `trap` cleanup.
3. Gagal unduh, arsip rusak, atau checksum tidak cocok → exit non-zero, file
   tidak dieksekusi.
4. Memvalidasi modul wajib ada di arsip.
5. Bila bukan root, meminta `sudo`/`doas` untuk menjalankan `setup.sh` dari
   arsip. Tidak ada `curl | sh` sebagai root dan tidak ada TLS bypass.
6. Menjalankan `setup.sh` yang sama dengan instalasi manual.

> Menjalankan skrip langsung dari internet berarti mempercayai isi skrip itu.
> Alternatif yang lebih aman: unduh `setup.sh`, periksa isinya, lalu jalankan
> `sh setup.sh`; atau clone repo dan jalankan `sudo sh setup.sh`.

## Instalasi manual (dari repo)

```sh
sudo sh setup.sh
sudo sh setup.sh --help              # daftar opsi dan env (tanpa root)
sudo sh setup.sh --ref main          # opsi sama
sudo sh setup.sh gpu-check           # hanya laporan GPU, tanpa root
```

Aman diulang. Langkah yang sudah ada dilewati; unduhan model dilanjutkan.

## Environment yang berguna

| Variabel | Default | Fungsi |
|---|---|---|
| `GH0ST_ROOT` | `/opt/gh0st-pi` | akar artefak |
| `GH0ST_REF` | `main` | branch/tag untuk one-line installer |
| `GH0ST_TARBALL_SHA256` | kosong | pin checksum arsip one-line |
| `GH0ST_INSTALL_BROWSER` | `1` | pasang `firefox` + `geckodriver` via xbps |
| `GH0ST_INSTALL_PI` | `1` | pasang Pi |
| `GH0ST_INSTALL_HEXSTRIKE` | `1` | pasang HexStrike |
| `GH0ST_SYNC_PI_MCP` | `1` | sinkronkan MCP aktif ke Pi setelah setup |
| `GH0ST_DOWNLOAD_ALL_MODELS` | `0` | `1` = unduh semua kandidat model |
| `MODELS_LIST` | hanya Qwen3-4B | baris `repo\|file` yang diunduh |
| `GH0ST_DEFAULT_MODEL` | `Qwen3-4B-Q4_K_M.gguf` | model aktif awal |
| `GH0ST_BACKEND` | `cpu` | `cpu/cuda/rocm/vulkan/auto` |
| `GH0ST_CTX` | `16384` | ukuran konteks llama |
| `GH0ST_PORT` | `8080` | port llama lokal |
| `HEX_PORT` | `8888` | port API HexStrike (selalu bind 127.0.0.1) |
| `GH0ST_ROUTER_PORT` | `8090` | port endpoint OpenAI-compatible Task Router (bind 127.0.0.1) |
| `GH0ST_SYNC_PI_ROUTING` | `1` | daftarkan provider `gh0st-router` ke Pi |
| `GH0ST_AUTOSTART` | `0` | `1` = service llama nyala saat boot |
| `PI_VERSION` | `1.5.2` | versi Pi (minimal 1.5 untuk `pi mcp`) |
| `PI_EXT_LIST` | `pi-llama-cpp@0.17.0 pi-web-access@0.48.0` | ekstensi Pi |

Contoh:

```sh
sudo sh setup.sh                                         # default CPU, Qwen3-4B, Pi + HexStrike
sudo env GH0ST_BACKEND=vulkan sh setup.sh
sudo env MODELS_LIST='unsloth/Qwen3-8B-GGUF|Qwen3-8B-Q4_K_M.gguf' sh setup.sh
sudo env GH0ST_INSTALL_BROWSER=0 sh setup.sh
```

## Urutan tahapan

1. Preflight (root, xbps, runit, validasi config).
2. Tulis state file `$GH0ST_ROOT/.gh0st-pi-state`.
3. Pasang dependency inti + browser (firefox/geckodriver).
4. Deteksi GPU, pasang llama dan model default.
5. Env shell user, service runit llama, tes `/v1/models`.
6. Pasang Pi dan ekstensi.
7. Pasang HexStrike:
   - bila `hexstrike-ai/` ada di repo (instalasi dari repo/one-line), source
     modular lokal disalin ke `$HEX_DIR`;
   - jika tidak ada, clone upstream pada `HEX_REF`.
   - venv dibuat di `$HEX_ENV`, requirement dipasang sebagai user.
8. Pasang runtime `$GH0ST_ROOT/app`, CLI `gh0st-ai`, dan skill Pi.
9. Pasang service runit `gh0st-router` (Task Router OpenAI-compatible di
   `127.0.0.1:$GH0ST_ROUTER_PORT`) dan daftarkan provider `gh0st-router` ke
   Pi (`models.json` + default `gh0st-router/gh0st-auto`).
10. Sinkronkan MCP aktif ke Pi.
11. Harden permission dan ringkasan.

## Setelah instalasi

```sh
gh0st-ai start            # nyalakan llama
gh0st-ai doctor           # cek kesehatan
gh0st-ai status
gh0st-ai mcp start hexstrike   # opsional: jalankan API HexStrike
gh0st-ai skills check          # validasi skill lokal
pi                             # model lokal + MCP + skills
```

Lihat `docs/troubleshooting/common-issues.md` bila ada langkah yang gagal.
