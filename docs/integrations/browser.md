# Integrasi Browser Automation

Browser Automation adalah satu modul bersama di
`hexstrike-ai/modules/browser_automation/` yang dipakai semua agent melalui
module registry dan toolset. Tidak ada implementasi Selenium terpisah di tiap
agent.

## Teknologi

- Selenium WebDriver (di venv HexStrike, `requirements.txt`).
- Firefox (binary sistem).
- GeckoDriver (binary sistem; auto-download hanya jika
  `geckodriver.auto_download: true` di `hexstrike-ai/config/browser.yaml`).

## Provider dependency

`setup.sh` mencoba memasang `firefox` dan `geckodriver` via xbps
(`GH0ST_INSTALL_BROWSER=0` untuk melewati). Kegagalan memasang browser tidak
menghentikan setup; Browser Automation dilaporkan tidak tersedia sampai
dependency dipasang.

Cek status:

```sh
gh0st-ai browser status
gh0st-ai doctor
```

Perintah ini memeriksa binary di PATH, modul Selenium di venv HexStrike, dan
(endpoint) `/api/platform/browser` bila API HexStrike berjalan.

## Komponen modul

- `manager.py`: Browser Manager (deteksi, batas sesi, profil terisolasi,
  cleanup).
- `session.py`: Session Manager.
- `controller.py`: WebDriver Controller.
- `inspector.py`: Page Inspector (DOM, link, form, script, teknologi).
- `network_monitor.py`: Network Monitor (WebDriver BiDi bila tersedia).
- `security_analyzer.py`: Security Analyzer (client-side/DOM XSS signal).
- `tools.py`: Browser Tools (operasi tervalidasi).
- `exceptions.py`: Exception Handling.
- `schemas.py`: operation metadata/schema dan config loader.

## Fitur

Membuka URL, navigasi, sesi terisolasi, inspeksi DOM, request/response yang
dapat diakses, cookie/header sesuai izin, screenshot, analisis DOM XSS/client
side, alur autentikasi (dengan approval), timeout dan pemulihan sesi,
penutupan session/proses dan profil sementara.

## Integrasi agent

- `BrowserAgent`: alur utama (recon, security, auth, interaction, full).
- `WebSecurityAgent`, `APISecurityAgent`, `ReconAgent`, `BugBountyAgent`
  memakai helper `BaseAgent.run_browser_recon/run_browser_analysis` lewat
  opsi `browser: true`. Kegagalan browser dilaporkan sebagai `error`, bukan
  kegagalan total agent.
- Navigasi hasil `browser_click`/`browser_submit` juga dicek terhadap scope;
  halaman yang keluar scope di-unload ke `about:blank` dan operasi ditolak.
- `browser_start` tanpa parameter `headless` memakai nilai `browser.yaml`.
- Lokasi tunggal modul tetap `hexstrike-ai/modules/browser_automation/`,
  engine di `hexstrike-ai/integrations/browser/`, dan konfigurasi di
  `hexstrike-ai/config/browser.yaml`; tidak ada salinan di root.

## Konfigurasi

`hexstrike-ai/config/browser.yaml` (dapat dioverride lewat
`HEXSTRIKE_BROWSER_CONFIG`): engine `firefox`, path binary, headless, private
mode, batas sesi, timeout, network monitoring, dan scope browser.

## Melalui MCP

```text
browser_control(operation="browser_check")
browser_control(operation="browser_start", target="http://127.0.0.1:8000/")
browser_control(operation="browser_stop", params_json="{\"session_id\":\"...\"}")
```

Form submission dan eksekusi script memerlukan approval
`sensitive_browser_action` dan approval token.
