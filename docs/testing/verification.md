# Verifikasi yang Belum Selesai

> Status proyek: gh0st-Pi sedang dibangun ulang menggunakan
> `Freebuff-Deepseek V4.1 Flash Fast | High`. Pengembangan akan dilanjutkan
> pada pertengahan tahun 2027.

Dokumen ini berisi hal yang belum terverifikasi di mesin pengembangan T4n OS
dan langkah nyata untuk memverifikasinya. Hasil otomatis yang sudah lulus ada
di [testing.md](testing.md).

## Aturan sebelum mulai

- Jalankan di VM T4n OS bersih atau snapshot yang bisa dipulihkan. Jangan
  menjalankan `setup.sh`/`uninstall.sh` penuh di mesin kerja tanpa snapshot.
- Pakai akun user biasa dengan `sudo`/`doas`, bukan login root.
- Jangan mencetak nilai API key/token. Cukup pakai `gh0st-ai provider list`.
- Uji tool keamanan hanya pada target yang Anda miliki atau punya izin
  tertulis (mis. `http://127.0.0.1:8000` atau lab sendiri).
- Simpan output perintah sebagai bukti (mis. `tee /tmp/verify-V1.log`).

## Ringkasan item

| ID | Area | Belum terverifikasi | Cara singkat |
|---|---|---|---|
| V1 | Instalasi | `sudo sh setup.sh` penuh dari repo | Jalankan di VM, cek langkah 1-11 selesai |
| V2 | One-line installer | unduh nyata via curl/wget dari GitHub, `--ref`, checksum, sudo/doas | Jalankan one-line di VM + kasus checksum salah |
| V3 | Idempoten | setup diulang, unduhan model dilanjutkan | Jalankan `setup.sh` dua kali, bandingkan hasil |
| V4 | Model + llama | unduhan GGUF nyata, SHA256, service runit llama, inferensi `/v1/models` | Setup model, cek `sv status llama`, `routing test` |
| V5 | GPU | backend `vulkan`/`cuda`/`rocm`/`auto` dengan model nyata | Set `GH0ST_BACKEND=vulkan`, restart, cek log llama |
| V6 | Router + Pi | service `gh0st-router` aktif dan Pi memakai model `gh0st-auto` | `sv status gh0st-router`, `pi --print` |
| V7 | MCP + skill di Pi | `pi mcp list` nyata, panggil tool HexStrike dari Pi, skill dimuat sesi Pi | `gh0st-ai mcp sync`, cek `~/.pi/agent/skills/gh0st-pi/`, jalankan prompt |
| V8 | Browser live | Firefox + GeckoDriver nyata; 5 test live di-skip | Pasang GeckoDriver, jalankan pytest live + `browser_control` |
| V9 | HexStrike nyata | agent dengan nmap/nuclei/ffuf/dll dan approval/scope nyata | Jalankan agent pada lab lokal berizin |
| V10 | Cloud/OmniRoute | koneksi OmniRoute atau provider cloud nyata | Aktifkan OmniRoute, `provider status`, `routing test` |
| V11 | Uninstall nyata | perubahan sistem nyata (service, user, symlink, rc, file) | Dry-run lalu uninstall di snapshot, `--keep-models` |
| V12 | Boot + resource | autostart runit dan pemakaian RAM/CPU nyata | Reboot VM, ukur RSS llama + agent |

## Detail langkah

### V1. Instalasi penuh `setup.sh`

Tujuan: memastikan seluruh tahap installer berjalan di T4n OS bersih.

```sh
# di VM T4n OS bersih, sebagai user biasa
cd ~
git clone <url-repo-anda> gh0st-Pi
cd gh0st-Pi
sudo sh setup.sh 2>&1 | tee /tmp/verify-v1.log
gh0st-ai doctor 2>&1 | tee -a /tmp/verify-v1.log
gh0st-ai status 2>&1 | tee -a /tmp/verify-v1.log
```

Kriteria lulus:
- Exit code `0`.
- `gh0st-ai doctor` tidak ada status `FAIL`.
- `$GH0ST_ROOT/.gh0st-pi-state` ada dan tercatat milik root.
- `gh0st-ai` ada di PATH, service `llama` dan `gh0st-router` terpasang di
  `/etc/sv/`, dan `~/.pi/agent/skills/gh0st-pi/` berisi 6 skill.
- Log tidak memuat API key/token.

### V2. One-line installer nyata

Tujuan: menguji bootstrap dengan jaringan nyata dan opsi keamanan.

```sh
# di VM snapshot baru
curl -fsSL <url-setup.sh> | sh -s -- --ref main 2>&1 | tee /tmp/verify-v2.log
# ulangi dengan wget
wget -qO- <url-setup.sh> | sh 2>&1 | tee -a /tmp/verify-v2.log
```

Lalu uji dua kasus gagal di snapshot terpisah:
- `GH0ST_TARBALL_SHA256=000...` harus gagal sebelum `setup.sh` dijalankan.
- `--ref v1.0.0` (tag) dan `--ref main` (branch) harus mengunduh ref yang benar.

Kriteria lulus: installer bersih, tidak ada file sementara tertinggal, checksum
salah menghentikan proses, dan `sudo`/`doas` hanya dipakai untuk tahap
instalasi.

### V3. Setup idempoten

Tujuan: memastikan `setup.sh` aman diulang.

```sh
sudo sh setup.sh
sudo sh setup.sh
```

Kriteria lulus:
- Run kedua selesai tanpa error.
- Tidak ada entri ganda di `~/.pi/agent/models.json`, `~/.pi/agent/mcp.json`,
  atau blok env `~/.profile`/rc shell.
- Unduhan model yang sudah ada tidak diunduh ulang dari nol.

### V4. Model GGUF nyata dan service llama

```sh
gh0st-ai model
sudo sv status llama
curl -fsS http://127.0.0.1:8080/v1/models
gh0st-ai routing test "jelaskan cara kerja ELF" --max-tokens 100
```

Kriteria lulus:
- File GGUF lolos cek header `GGUF` dan SHA256 (bila header tersedia).
- `sv status llama` menunjukkan `run`.
- `/v1/models` mengembalikan model aktif.
- `routing test` selesai di tier lokal dan log
  `$GH0ST_ROOT/state/router-usage.jsonl` tidak memuat isi prompt/secret.
- Proses llama berjalan sebagai user `_llama`.

### V5. Backend GPU

Hanya bila target punya GPU yang didukung.

```sh
sh setup.sh gpu-check
sudo env GH0ST_BACKEND=vulkan sh setup.sh
sudo sv restart llama
gh0st-ai logs
gh0st-ai routing test "halo" --max-tokens 20
```

Kriteria lulus: llama tetap hidup dengan backend yang dipilih, log menunjukkan
backend yang benar, dan inferensi berhasil. Catat bila target hanya Intel iGPU
(rekomendasi default tetap `cpu`).

### V6. Service router dan Pi dengan model nyata

```sh
sudo sv status gh0st-router
curl -fsS http://127.0.0.1:8090/health
curl -fsS http://127.0.0.1:8090/v1/models
pi --print "tulis fungsi shell untuk cek disk"
```

Kriteria lulus:
- `/health` sehat, `/v1/models` memuat `gh0st-auto` (dan `gh0st-local`).
- `pi --print` menjawab memakai model lokal lewat `gh0st-router/gh0st-auto`
  (bukan provider cloud).
- Log `router-usage.jsonl` mencatat request Pi.

### V7. MCP HexStrike dan skill di sesi Pi nyata

```sh
gh0st-ai mcp sync
pi mcp list
gh0st-ai mcp start hexstrike
gh0st-ai mcp test hexstrike
pi --print "gunakan tool hexstrike_health lalu laporkan hasilnya"
ls ~/.pi/agent/skills/gh0st-pi/*/SKILL.md
pi --print "review kode ini dengan skill code-review-security"
```

Kriteria lulus:
- `pi mcp list` hanya menampilkan MCP yang enabled (default `hexstrike`).
- Prompt di Pi memanggil tool MCP dan mendapat hasil health.
- Skill tampil di sesi Pi dan dimuat saat tugas relevan tanpa memuat semua
  skill sekaligus.
- `gh0st-ai mcp sync` tidak menimpa MCP lain milik user.

### V8. Browser Automation live

Prasyarat: Firefox dan GeckoDriver nyata terpasang.

```sh
gh0st-ai browser status
cd hexstrike-ai
.venv/bin/python -m pytest -q tests/integration/test_browser_agent.py
# atau seluruh test:
.venv/bin/python -m pytest -q
```

Lalu jalankan API HexStrike dan uji lewat MCP pada halaman lokal:

```text
browser_control(operation="browser_check")
browser_control(operation="browser_start", target="http://127.0.0.1:8000/")
browser_control(operation="browser_stop", params_json="{\"session_id\":\"...\"}")
```

Kriteria lulus:
- `browser status` menunjukkan Firefox, GeckoDriver, dan Selenium terdeteksi.
- Test live browser lulus (tidak di-skip).
- Sesi membuka halaman lokal, menutup sesi, dan profil sementara dibersihkan.
- Navigasi keluar scope ditolak; aksi submit/script meminta approval.

### V9. HexStrike agent dan tool eksternal nyata

Gunakan hanya target lab sendiri, mis. server lokal `http://127.0.0.1:8000`.

```sh
gh0st-ai mcp start hexstrike
# dari Pi atau klien MCP:
gh0st_ai(agent="recon", target="127.0.0.1", options={"ai": true})
gh0st_ai(agent="web_security", target="http://127.0.0.1:8000", options={"browser": true})
```

Kriteria lulus:
- Tool yang tidak terpasang dilaporkan sebagai skipped, bukan crash.
- Target di luar `config/scope.yaml` ditolak.
- Aksi aktif (`ffuf`, submit form) ditolak tanpa approval token dan berhasil
  dengan token.
- Analisis AI (`ai: true`) memakai shared Task Router dan tidak pindah tier
  diam-diam.

### V10. OmniRoute / cloud nyata

Gunakan kunci uji, jangan kunci produksi.

```sh
export GH0ST_OMNIROUTE_ENDPOINT=http://127.0.0.1:20128/v1
export OMNIROUTE_API_KEY=...        # isi di shell, jangan di repo
gh0st-ai provider list
gh0st-ai provider status
# setelah config transport: omniroute dan profile local/cloud siap:
gh0st-ai routing test "halo" --max-tokens 20
```

Kriteria lulus:
- `provider status` lokal/cloud sesuai konfigurasi.
- Transport `omniroute` berfungsi; kegagalan lokal tidak berpindah ke cloud.
- Endpoint non-localhost ditolak tanpa `GH0ST_ALLOW_REMOTE_GATEWAY=1`.
- Secret tidak muncul di output/log.

### V11. Uninstall nyata

Di snapshot yang bisa dipulihkan:

```sh
sudo sh uninstall.sh --dry-run 2>&1 | tee /tmp/verify-v11-dry.log
sudo sh uninstall.sh --keep-models -y 2>&1 | tee /tmp/verify-v11.log
```

Periksa setelah uninstall:
- Service `llama` dan `gh0st-router` dilepas dari runit; user `_llama` dan
  `/var/lib/llama` sesuai kebijakan.
- Symlink `gh0st-ai`/`llama` dan file di `$GH0ST_ROOT` dibersihkan (kecuali
  model dengan `--keep-models` dan workspace tanpa `--purge-workspace`).
- Blok env gh0st-pi di rc shell user hilang; baris lain tidak berubah.
- Pi, `~/.pi`, dan tool eksternal tidak terhapus.
- Di snapshot terpisah uji `--purge-all -y` dan `--try-pi-uninstall`.
- `--dry-run` tidak mengubah file/service (bandingkan checksum state).

### V12. Boot, hardening, dan resource

```sh
# snapshot: set GH0ST_AUTOSTART=1, lalu reboot
sudo env GH0ST_AUTOSTART=1 sh setup.sh
sudo reboot
# setelah login:
gh0st-ai status
sudo sv status llama
sv status gh0st-router
ss -ltnp | grep -E ':(8080|8090|8888|20128)\b'
free -h
```

Kriteria lulus:
- Hanya service yang diminta yang menyala saat boot; MCP tidak menyala
  otomatis.
- Port 8080, 8090, 8888 hanya bind `127.0.0.1` (kecuali konfigurasi eksplisit).
- File state mode `600`, binari milik root, model terbaca user `_llama`.
- Catat RSS llama + HexStrike + model pada 16 GB; putuskan apakah `GH0ST_CTX`
  perlu diturunkan (mis. 8192 untuk model 7B/8B/9B).

## Urutan yang disarankan

1. V1 -> V4 -> V6 -> V7 (jalur utama lokal).
2. V8 -> V9 (keamanan dan browser di lab).
3. V3 -> V2 -> V11 -> V12 (instalasi ulang, one-line, uninstall, boot).
4. V5 dan V10 terakhir bila hardware/cloud tersedia.
