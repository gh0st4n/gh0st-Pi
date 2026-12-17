# Model

## Registry model

`config/ai/models.yaml` adalah registry untuk model lokal (GGUF) dan profil
cloud. Setiap entri memuat:

- `id`, `file`, `repo` (unduhan), `tier`, `context`;
- `capabilities` yang dipakai Task Router untuk memilih tier/model;
- `default`, `manual_only`, `preferred_for` (opsional).

Kandidat awal:

| Model | Repo | Context | Capability utama |
|---|---|---|---|
| `Qwen3-4B-Q4_K_M.gguf` (default) | `unsloth/Qwen3-4B-GGUF` | 16384 | chat, tools, soft coding, debugging, review, recon, browser |
| `Qwen3-8B-Q4_K_M.gguf` | `unsloth/Qwen3-8B-GGUF` | 16384 | tambah hard coding, web/api security, vulnerability |
| `Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf` | `unsloth/Qwen2.5-Coder-7B-Instruct-GGUF` | 16384 | hard coding, reverse engineering |
| `Qwen2.5-Coder-3B-Instruct-Q4_K_M.gguf` | `unsloth/Qwen2.5-Coder-3B-Instruct-GGUF` | 16384 | chat, soft coding, fallback RAM kecil |
| `glm-4-9b-chat-abliterated-Q4_K_M.gguf` | `bartowski/glm-4-9b-chat-abliterated-GGUF` | 8192 | manual_only (bukan pilihan otomatis) |

Profil cloud ada di `cloud_models` (mis. `cloud-default`,
`cloud-backup-default`) dengan context besar dan capability `long_context`.

## Unduh model

Default setup hanya mengunduh model default. Mengunduh semua kandidat
sekaligus tidak dilakukan otomatis:

```sh
sudo env GH0ST_DOWNLOAD_ALL_MODELS=1 sh setup.sh
# atau pilih tertentu:
sudo env MODELS_LIST='unsloth/Qwen3-8B-GGUF|Qwen3-8B-Q4_K_M.gguf' sh setup.sh
```

Unduhan memakai `curl -C -` (bisa dilanjutkan), memeriksa header `GGUF`, dan
membandingkan SHA256 dengan `x-linked-etag` dari Hugging Face bila tersedia.

## Ganti model aktif

```sh
gh0st-ai model                      # daftar file .gguf yang terpasang
gh0st-ai model 2                    # ganti berdasarkan nomor
gh0st-ai model qwen2.5-coder        # ganti berdasarkan sebagian nama
```

Perintah ini menulis ke `/etc/sv/llama/conf` (butuh root) dan memuat ulang
service bila sedang berjalan.

## Menghapus model

Hapus file `.gguf` yang diinginkan dari `$LLAMA_MODELS` (default
`/opt/gh0st-pi/models`) setelah memastikan bukan model aktif. `uninstall.sh`
menghapus file yang tercatat di state (kecuali `--keep-models`).

Validasi registry menolak: model lokal kosong, ID model duplikat, lebih dari
satu `default: true`, dan `preferred_for` yang bukan kategori routing.

## Catatan model lokal kecil

- Jangan memuat semua MCP/skill sekaligus; registry MCP default hanya
  mengaktifkan `hexstrike` dan sinkronisasi memakai exposure `deferred`.
- Gunakan context secukupnya: `sudo env GH0ST_CTX=8192 sh setup.sh` untuk model
  7B/8B/9B bersamaan dengan HexStrike di RAM 16 GB.
- Task berat dengan context > 16K akan diarahkan ke cloud bila cloud aktif.
