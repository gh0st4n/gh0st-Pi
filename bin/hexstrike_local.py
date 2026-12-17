#!/usr/bin/env python3
"""Peluncur HexStrike yang HANYA mendengarkan di 127.0.0.1.

Mengapa ada: server HexStrike (upstream DAN refactor modular) bisa memanggil
app.run(host="0.0.0.0", ...) dan endpoint berisiko tinggi tanpa autentikasi.
Dijalankan langsung, siapa pun di jaringan yang sama bisa menjalankan perintah
di mesin ini. Peluncur ini membuat objek Flask 'app' lalu menjalankannya dengan
host 127.0.0.1 dan debug=False; source HexStrike TIDAK diubah.

Layout yang didukung (urut prioritas):
  1. modular : $HEX_DIR/api/app.py          dengan factory create_app()
  2. modular : $HEX_DIR/hexstrike/api/app.py dengan factory create_app()
  3. legacy  : objek 'app' di $HEX_DIR/hexstrike_server.py
"""
import argparse
import importlib
import os
import sys


def _load_modular(hex_dir):
    candidates = (
        ("hexstrike/api/app.py", "hexstrike.api.app"),
        ("api/app.py", "api.app"),
    )
    for rel_path, module_name in candidates:
        if not os.path.isfile(os.path.join(hex_dir, rel_path)):
            continue
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:
            sys.exit(
                "[gh0st-pi] HexStrike modular gagal dimuat dari %s: %s: %s. "
                "Cek dependency venv (pip install -r requirements.txt)."
                % (rel_path, type(exc).__name__, exc)
            )
        factory = getattr(module, "create_app", None)
        if callable(factory):
            try:
                app = factory()
            except Exception as exc:
                sys.exit(
                    "[gh0st-pi] create_app() HexStrike gagal (%s): %s: %s. "
                    "Cek log/konfigurasi HexStrike." % (rel_path, type(exc).__name__, exc)
                )
            return app, "modular (%s)" % rel_path
    return None, None


def load_app(hex_dir):
    sys.path.insert(0, hex_dir)
    os.chdir(hex_dir)

    if os.environ.get("GH0ST_HEX_LEGACY") != "1":
        app, mode = _load_modular(hex_dir)
        if app is not None:
            return app, mode

    legacy_path = os.path.join(hex_dir, "hexstrike_server.py")
    if os.path.isfile(legacy_path):
        import hexstrike_server as hs  # import inisialisasi modul, bukan server
        if hasattr(hs, "app"):
            return hs.app, "legacy (hexstrike_server.py)"

    sys.exit(
        "[gh0st-pi] struktur HexStrike tidak dikenali (tidak ada api/app.py, "
        "hexstrike/api/app.py, maupun objek 'app' di hexstrike_server.py). "
        "JANGAN jalankan hexstrike_server.py langsung: bind-nya 0.0.0.0."
    )


def main():
    hex_dir = os.environ.get("HEX_DIR", "")
    if not hex_dir or not os.path.isdir(hex_dir):
        sys.exit(
            "[gh0st-pi] HEX_DIR tidak valid. Jalankan lewat 'gh0st-hexstrike'."
        )

    parser = argparse.ArgumentParser(description="HexStrike (localhost only)")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("HEXSTRIKE_PORT", "8888")))
    args = parser.parse_args()

    app, mode = load_app(hex_dir)
    print(
        "[gh0st-pi] HexStrike %s hanya di http://127.0.0.1:%d (debug dimatikan)"
        % (mode, args.port),
        flush=True,
    )
    app.run(host="127.0.0.1", port=args.port, debug=False,
            use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
