# Provider

Provider didefinisikan di `config/routing/routing.yaml` bagian `providers`,
dikelompokkan per tier (`local`, `cloud`) dan per transport (`direct`,
`omniroute`).

Setiap provider memiliki:

- `name`: nama unik untuk log dan CLI;
- `endpoint`: URL OpenAI-compatible yang berakhiran `/v1`
  (bisa memakai `${ENV:-default}`);
- `model`: `auto` (lokal, dari `GET /v1/models`) atau id model tetap;
- `api_key_env`: nama environment untuk Bearer token (opsional);
- `enabled`: `true/false`;
- `profile`: hanya informatif untuk OmniRoute.

## Default

| Tier | Transport | Provider | Endpoint default |
|---|---|---|---|
| local | direct | `llama-cpp` | `${GH0ST_LOCAL_ENDPOINT:-http://127.0.0.1:8080/v1}` |
| local | omniroute | `omniroute-local` | `${GH0ST_OMNIROUTE_ENDPOINT:-http://127.0.0.1:20128/v1}` |
| cloud | omniroute | `omniroute-cloud` | endpoint OmniRoute yang sama |
| cloud | omniroute | `omniroute-cloud-backup` (disabled) | endpoint OmniRoute |
| cloud | direct | `openai-compatible-cloud` (disabled) | `${GH0ST_CLOUD_BASE_URL}` |

Tier memilih tepat satu transport (`routing.tiers.<tier>.transport`), jadi
jalur gateway dan direct-local tidak dipakai bersamaan untuk request yang sama.

## Environment kunci

Nama variabel tidak disimpan di config; nilainya dibaca saat runtime:

- `OMNIROUTE_API_KEY` untuk provider OmniRoute;
- `GH0ST_CLOUD_API_KEY`, `GH0ST_CLOUD_BASE_URL`, `GH0ST_CLOUD_MODEL` untuk
  provider cloud OpenAI-compatible;
- `GH0ST_LOCAL_ENDPOINT`, `GH0ST_OMNIROUTE_ENDPOINT` untuk override endpoint.

Secret tidak pernah dicetak CLI dan di-redact dari pesan error/log.

## Cek provider

```sh
gh0st-ai provider list     # konfigurasi dan status env (set/unset, tanpa nilai)
gh0st-ai provider status   # probe GET /v1/models ke provider aktif
```

Provider yang endpoint-nya tidak dapat dihubungi ditampilkan sebagai
`TIDAK TERSEDIA` dengan alasan. Untuk lokal, router tetap melaporkan kegagalan
di tier lokal dan tidak pindah ke cloud.
