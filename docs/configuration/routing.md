# Routing

Konfigurasi utama: `config/routing/routing.yaml`.

```yaml
routing:
  strategy: automatic
  priority: local
  fallback:
    policy: same-tier
    max_provider_attempts: 3
    retry_per_provider: 1
    retry_delay_seconds: 1
    timeout_seconds: 120
  tiers:
    local:
      enabled: true
      transport: direct        # direct | omniroute
    cloud:
      enabled: true
      transport: omniroute     # omniroute | direct
      model: cloud-default
  privacy:
    mode: automatic            # automatic | local-only
    local_only_categories: []
    sensitive_detection: true  # true = prompt berisi credential dikunci ke lokal
```

Loader (`integrations/routing/config.py`) menolak:

- `strategy` selain `automatic`;
- `priority` selain `local`;
- `fallback.policy` selain `same-tier`;
- transport tier yang tidak ada di bagian `providers`;
- kategori `local_only_categories` yang tidak dikenal;
- `privacy.sensitive_detection` yang bukan boolean;
- endpoint transport `omniroute` yang bukan localhost, kecuali
  `GH0ST_ALLOW_REMOTE_GATEWAY=1` diset eksplisit.

## Pemilihan tier

1. Kategori task ditentukan dari `category` eksplisit atau keyword di
   `routing.classification`.
2. Capability dan kebutuhan context diambil dari `routing.categories`.
3. Bila `local-only` (opsi request, `privacy.mode`, atau kategori terdaftar di
   `local_only_categories`), tier harus `local`.
4. Bila tier diminta eksplisit, dipakai (cloud ditolak saat local-only).
5. Selain itu, lokal dipilih bila ada model lokal yang memenuhi capability dan
   context. Cloud dipilih **hanya** bila lokal tidak memenuhi dan cloud
   aktif/diizinkan.
6. Bila tidak ada tier yang memenuhi, router mengembalikan error jelas.

Model lokal yang `manual_only: true` tidak dipilih otomatis.

## Data sensitif

Bila `privacy.sensitive_detection: true` (default), router memindai `task` dan
isi `messages` dengan pola konservatif: blok private key, `password=`,
`api_key=`, `secret=`, `Authorization: Bearer ...`, AWS access key, token
`ghp_*`/`gho_*`, dan `sk-*`. Bila cocok, request dikunci ke tier `local`
(`local_only=true`, `sensitive=true`). Request dengan tier `cloud` eksplisit
ditolak dengan error jelas. Isi prompt tidak pernah dicatat ke log.

Untuk mematikan deteksi ini: set `privacy.sensitive_detection: false`.

## Same-tier fallback

- Provider di tier terpilih dicoba berurutan (maksimal
  `max_provider_attempts`), dengan `retry_per_provider` hanya untuk error
transport, timeout, dan HTTP transient (408, 425, 429, 5xx). Error HTTP 4xx
lain (mis. 401/403/404) langsung pindah ke provider berikutnya di tier yang
sama tanpa retry.
- Semua provider dalam tier yang sama; setelah semua gagal, router melempar
  error dan tidak menghubungi tier lain.
- Kegagalan lokal karena server mati adalah error lokal, bukan alasan pindah
  ke cloud. Cloud hanya dipilih sejak awal bila capability/context lokal
  memang tidak memenuhi.

## Mode local-only

```sh
gh0st-ai routing test --local-only "tulis shell script untuk backup"
```

Atau lewat config: `routing.privacy.mode: local-only`, atau daftar kategori di
`routing.privacy.local_only_categories`.

## Endpoint OpenAI-compatible lokal

Service runit `gh0st-router` menjalankan `gh0st-ai routing serve` di
`http://127.0.0.1:8090/v1` (port `GH0ST_ROUTER_PORT`, bind localhost; bind
remote butuh `GH0ST_ALLOW_REMOTE_ROUTER=1`). Endpoint:

- `GET /health`
- `GET /v1/models` → `gh0st-auto`, `gh0st-local`, dan `gh0st-cloud` (bila cloud aktif)
- `POST /v1/chat/completions` → meneruskan request ke shared Task Router,
  mendukung `stream: true` (SSE), `tools`, `tool_choice`, `extra` field.

Pi didaftarkan ke endpoint ini sebagai provider `gh0st-router` (default model
`gh0st-auto`) oleh `gh0st-ai routing pi-sync`. Lihat
[Integrasi Pi](../integrations/pi.md).

## Perintah CLI

```sh
gh0st-ai routing status
gh0st-ai routing explain "analisis seluruh repository"
gh0st-ai routing explain --local-only "buat PoC kecil"
gh0st-ai routing test "jelaskan cara kerja ELF" --max-tokens 200
gh0st-ai routing serve
gh0st-ai routing pi-sync | pi-unsync
```

Opsi `explain`/`test`: `--local-only`, `--category C`, `--model M`, `--tier T`,
`--max-tokens N`, `--json`. Output `explain` juga memuat field `sensitive`.

## Log pemakaian

Setiap keberhasilan/kegagalan dicatat ke
`$GH0ST_ROOT/state/router-usage.jsonl` (dapat dioverride dengan
`GH0ST_ROUTER_LOG`). Field: timestamp, event, category, tier, provider, model,
attempts, latency_ms, usage, error (jika gagal), local_only, sensitive,
retryable. Isi pesan dan API key tidak dicatat.
