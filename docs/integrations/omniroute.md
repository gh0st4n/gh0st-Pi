# OmniRoute dan Gateway Hybrid

OmniRoute adalah gateway OpenAI-compatible opsional untuk model lokal dan
cloud. OmniRoute **bukan dependency wajib**. Default gh0st-Pi memakai jalur
lokal langsung (`transport: direct` ke llama.cpp), sehingga gh0st-Pi tetap
berjalan tanpa OmniRoute.

## Posisi dalam arsitektur

```text
Pi / CLI / agent
       |
       v
gh0st-Pi Task Router (pilih tier lebih dulu)
       |
  +----+----+
  |         |
local      cloud
  |         |
OmniRoute  OmniRoute
Local      Cloud
  |         |
llama.cpp  provider cloud
```

Router menentukan tier; OmniRoute hanya memilih provider di dalam tier yang
sudah dipilih lewat profile terpisah (`profile: local` dan `profile: cloud`).
Jangan mengandalkan satu profil `auto` global untuk local-first.

## Mengaktifkan

1. Pasang dan jalankan OmniRoute di `127.0.0.1:20128` (atau endpoint lain).
2. Konfigurasi profile `local` dan `cloud` di OmniRoute. Untuk model lokal,
   tambahkan provider `llama-cpp` (default base URL
   `http://127.0.0.1:8080/v1`) atau provider OpenAI-compatible lain.
3. Ubah `config/routing/routing.yaml`:

```yaml
routing:
  tiers:
    local:
      enabled: true
      transport: omniroute     # sebelumnya: direct
    cloud:
      enabled: true
      transport: omniroute
```

4. Set endpoint/key bila perlu:

```sh
export GH0ST_OMNIROUTE_ENDPOINT=http://127.0.0.1:20128/v1
export OMNIROUTE_API_KEY=...        # bila profile membutuhkan auth
```

5. Verifikasi: `gh0st-ai provider status`, `gh0st-ai routing test "halo"`.

Catatan keamanan OmniRoute:

- Default endpoint berada di localhost port `20128`. gh0st-Pi menolak
  endpoint transport `omniroute` yang bukan localhost kecuali
  `GH0ST_ALLOW_REMOTE_GATEWAY=1` diset eksplisit.
- Ganti password dashboard default (`CHANGEME`) sebelum dipakai.
- Aktifkan `REQUIRE_API_KEY=true` dan isi API key bila gateway dipakai lebih
  dari satu proses/user.
- Jangan ekspos dashboard/API ke jaringan tanpa konfigurasi eksplisit.
- API key hanya dari environment; tidak disimpan di repo.

## Failover dan keamanan

- Provider dalam tier yang sama dicoba berurutan (`omniroute-cloud` lalu
  `omniroute-cloud-backup` bila di-enable).
- Tier tidak berpindah otomatis; kegagalan cloud tidak memanggil local dan
  sebaliknya.
- Jangan memakai `transport: omniroute` dan `pi-llama-cpp` direct bersamaan
  untuk request yang sama. Pilih satu jalur per request (transport tier).
- API key hanya dari environment; tidak disimpan di repo.

## Fallback bila OmniRoute tidak tersedia

Set `transport: direct` untuk local. Pi tetap bisa memakai `pi-llama-cpp`
langsung ke `http://127.0.0.1:8080/v1`. Untuk cloud, provider direct
OpenAI-compatible dapat diaktifkan di bagian `providers.cloud.direct`.

## Evaluasi 9Router vs OmniRoute

Evaluasi dilakukan dari repository dan dokumentasi publik masing-masing
per Desember 2026; belum ada uji benchmark di mesin T4n OS untuk kedua gateway.

| Kriteria | OmniRoute | 9Router |
| --- | --- | --- |
| Lisensi / sumber | Open source MIT, `cheaper-inference/OmniRoute` | Open source MIT, `decolua/9router` |
| Dukungan provider | Sangat banyak (ratusan provider cloud + 14 provider lokal) | 60+ provider, fokus subscription/cheap/free |
| Model lokal | `llama-cpp`, Ollama, LM Studio, vLLM, dll | Endpoint OpenAI-compatible kustom |
| API OpenAI-compatible | Ya, ditambah format Anthropic/Gemini/Responses | Ya, OpenAI-compatible |
| Routing/fallback | Combo dengan banyak strategi (priority, weighted, quota, dll), circuit breaker | Combo berurutan dengan fallback 3 tier (subscription -> cheap -> free) |
| Manajemen provider | Dashboard + combo + usage tracking + token compression | Dashboard + quota tracking + OAuth provider |
| Instalasi di T4n OS | `npm install -g omniroute` (butuh Node 22/24 LTS) atau Docker | `npm install -g 9router` (Node 20+) atau Docker |
| Keamanan credential | Credential terenkripsi AES-256-GCM di SQLite lokal; key/guardrail sebagian opt-in; ganti password default `CHANGEME` | Default lebih lemah: `INITIAL_PASSWORD=123456`, `REQUIRE_API_KEY=false`, Docker bind `0.0.0.0`, Cloud Sync opsional |
| Maintenance | Rilis aktif; perubahan cepat; banyak fitur | Rilis aktif; ada riwayat advisory keamanan yang sudah diperbaiki di versi baru |
| Resource | Proses Node + SQLite; lebih berat karena fitur banyak | Proses Node; lebih ringan/sederhana |

**Keputusan:** gh0st-Pi mengutamakan OmniRoute sebagai kandidat gateway hybrid
karena mendukung provider lokal (`llama-cpp`) dan cloud dalam satu gateway
dengan combo yang bisa dipisah per tier, serta kontrol keamanan lokal yang
lebih kuat. 9Router tidak dipakai default karena default keamanannya lebih
lemah dan fokusnya pada pooling subscription, bukan pemisahan tier lokal/cloud.

Integrasi gateway tetap opsional: tidak ada kode gh0st-Pi yang mewajibkan
OmniRoute, dan jalur `direct` adalah default yang sudah berfungsi tanpa
gateway. Konfigurasi dan CLI sudah tersedia, tetapi koneksi ke instance
OmniRoute nyata belum diuji di mesin pengembangan ini.
