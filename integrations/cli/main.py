"""gh0st-ai management commands implemented in Python.

Shell-level service control and model switching stay in bin/gh0st-ai. This
module contains command handlers for routing and MCP management. Read-only
system diagnostics live in integrations/diagnostics.py.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from integrations.common import ConfigError, config_dir, resolve_paths
from integrations.diagnostics import (
    browser_diagnostics,
    hexstrike_state,
    llama_state,
    mask_secret_url,
    pi_status,
    router_state,
)
from integrations.mcp import MCPController, MCPRegistryError, load_registry
from integrations.routing import (
    RouteRequest,
    RoutingError,
    TaskRouter,
    load_routing_config,
)
from integrations.skills import check_skills, load_skill_text, match_skills

USAGE = """gh0st-ai - manajemen ekosistem gh0st-Pi

Perintah:
  gh0st-ai status                     ringkasan layanan, routing, MCP, browser
  gh0st-ai doctor                     pemeriksaan kesehatan lengkap
  gh0st-ai config [show|validate]     tampilkan / validasi konfigurasi
  gh0st-ai model [nomor|nama]         lihat / ganti model aktif (shell)
  gh0st-ai routing status             ringkasan kebijakan routing
  gh0st-ai routing explain [opsi] <task>
  gh0st-ai routing test [opsi] <prompt>
        opsi: --local-only --category C --model M --tier T --max-tokens N
  gh0st-ai routing serve [--host H] [--port N]  endpoint OpenAI-compatible lokal
  gh0st-ai routing pi-sync [--base-url URL] [--keep-default]  daftarkan router ke Pi
  gh0st-ai routing pi-unsync          lepas provider router dari Pi
  gh0st-ai provider list|status       daftar dan cek ketersediaan provider
  gh0st-ai mcp list|status            daftar dan status MCP server
  gh0st-ai mcp enable|disable <name>
  gh0st-ai mcp start|stop|restart <name>
  gh0st-ai mcp logs|test <name>
  gh0st-ai mcp sync                   sinkronkan MCP aktif ke Pi
  gh0st-ai skills [list|match|show|check]
        list  : daftar skill + ukuran (baris/byte/estimasi token)
        match : cari skill lokal yang cocok dengan deskripsi tugas
        show  : tampilkan isi satu skill
        check : validasi metadata dan ukuran skill
  gh0st-ai browser [status|check]     diagnostik Firefox/GeckoDriver/Selenium
  gh0st-ai service start|stop|restart|status
  gh0st-ai logs                       lihat log llama (Ctrl+C keluar)
  gh0st-ai start|stop|restart|test    kompatibilitas perintah lama
  gh0st-ai url|think on|off           kompatibilitas perintah lama
  gh0st-ai help

Exit code: 0 sukses, 1 error, 2 argumen salah.
"""


def _out(text: str = "") -> None:
    sys.stdout.write(text + "\n")


def _err(text: str) -> None:
    sys.stderr.write(f"gh0st-ai: {text}\n")


# -- commands --------------------------------------------------------------

def cmd_status(args: List[str]) -> int:
    paths = resolve_paths()
    _out("=== gh0st-Pi status ===")
    llama = llama_state(paths)
    _out(f"llama       : {llama['service_status'] or 'tidak diketahui'}")
    _out(f"AI endpoint : {llama['url']}/v1  ({'SIAP' if llama['ready'] else 'belum siap'})")
    _out(f"Model aktif : {llama['model_file'] or '?'}  "
         f"({'ada' if llama['model_exists'] else 'file tidak ada'})")
    try:
        router = TaskRouter()
        st = router.status()
        _out(f"Routing     : strategy={st['strategy']} priority={st['priority']} "
             f"fallback={st['fallback'].get('policy')}")
        _out(f"  local     : enabled={st['tiers']['local']['enabled']} "
             f"transport={st['tiers']['local']['transport']} "
             f"providers={', '.join(st['tiers']['local']['providers']) or '-'}")
        _out(f"  cloud     : enabled={st['tiers']['cloud']['enabled']} "
             f"transport={st['tiers']['cloud']['transport']} "
             f"providers={', '.join(st['tiers']['cloud']['providers']) or '-'}")
    except (ConfigError, RoutingError) as exc:
        _out(f"Routing     : ERROR {exc}")
    router_api = router_state(paths)
    _out(f"Router API  : {'sehat' if router_api['healthy'] else 'tidak berjalan'} "
         f"({router_api['url']})")
    hex_state = hexstrike_state(paths)
    _out(f"HexStrike   : {'sehat' if hex_state['healthy'] else 'tidak berjalan'} "
         f"({hex_state['url']})")
    browser = browser_diagnostics(paths)
    _out(f"Browser     : firefox={browser['firefox']} geckodriver={browser['geckodriver']} "
         f"selenium={browser['selenium']}")
    try:
        registry = load_registry(paths=paths)
        enabled = [s.name for s in registry.enabled_servers()]
        _out(f"MCP enabled : {', '.join(enabled) or '(tidak ada)'}")
    except ConfigError as exc:
        _out(f"MCP         : ERROR {exc}")
    pi = pi_status(paths)
    _out(f"Pi          : {pi['binary']} {pi['version']}".rstrip())
    default = "/".join(x for x in (pi["default_provider"], pi["default_model"]) if x)
    _out(f"Pi default  : {default or '(otomatis)'}")
    _out(f"Pi MCP      : {', '.join(pi['mcp_servers']) or '(belum ada)'}")
    return 0


def cmd_doctor(args: List[str]) -> int:
    paths = resolve_paths()
    checks: List[Tuple[str, str, str]] = []  # (status, name, detail)

    def add(name: str, ok: bool, detail: str, *, warn_only: bool = False) -> None:
        checks.append(("ok" if ok else ("warn" if warn_only else "FAIL"), name, detail))

    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    add("python", sys.version_info >= (3, 9), py_ver)
    try:
        import yaml  # type: ignore
        add("pyyaml", True, getattr(yaml, "__version__", "ok"))
    except ImportError:
        add("pyyaml", False, "pasang: sudo xbps-install -S python3-yaml")

    add("curl", bool(shutil.which("curl")), shutil.which("curl") or "tidak ditemukan")
    add("sv", bool(shutil.which("sv")), shutil.which("sv") or "tidak ditemukan", warn_only=True)

    try:
        load_routing_config()
        add("routing config", True, str(config_dir() / "routing" / "routing.yaml"))
    except ConfigError as exc:
        add("routing config", False, str(exc))
    try:
        load_registry(paths=paths)
        add("mcp config", True, str(config_dir() / "mcp" / "servers.yaml"))
    except ConfigError as exc:
        add("mcp config", False, str(exc))
    skills = check_skills()
    skills_detail = (
        f"{skills['count']} skill, {skills['total_lines']} baris, "
        f"~{skills['estimated_tokens']} token"
    )
    if skills["issues"]:
        skills_detail += f", {len(skills['issues'])} issue"
    add("skills", skills["ok"] and not skills["issues"], skills_detail)

    llama = llama_state(paths)
    add("llama binary", (Path(paths["LLAMA_HOME"]) / "bin" / "llama").is_file(),
        str(Path(paths["LLAMA_HOME"]) / "bin" / "llama"), warn_only=True)
    add("llama service", llama["ready"], llama["service_status"] or "tidak berjalan",
        warn_only=True)
    add("model aktif", llama["model_exists"], llama["model_file"] or "tidak diketahui",
        warn_only=True)

    venv_python = Path(paths["HEX_ENV"]) / "bin" / "python"
    mcp_script = Path(paths["HEX_DIR"]) / "hexstrike_mcp_modular.py"
    add("hexstrike install", venv_python.is_file() and mcp_script.is_file(),
        f"{venv_python} | {mcp_script}", warn_only=True)
    hex_state = hexstrike_state(paths)
    add("hexstrike API", hex_state["healthy"], hex_state["url"], warn_only=True)

    browser = browser_diagnostics(paths)
    add("firefox", not browser["firefox"].startswith("("), browser["firefox"], warn_only=True)
    add("geckodriver", not browser["geckodriver"].startswith("("), browser["geckodriver"],
        warn_only=True)
    add("selenium", browser["selenium"] not in ("tidak terpasang", "venv HexStrike belum ada"),
        browser["selenium"], warn_only=True)

    pi = pi_status(paths)
    add("pi", pi["version"] != "" or not pi["binary"].startswith("("),
        f"{pi['binary']} {pi['version']}".strip(), warn_only=True)
    pi_has_llama = any("pi-llama-cpp" in str(pkg) for pkg in pi["packages"])
    add("pi-llama-cpp", pi_has_llama, ", ".join(map(str, pi["packages"])) or "belum ada",
        warn_only=True)
    add("pi MCP: hexstrike", "hexstrike" in pi["mcp_servers"],
        f"terdaftar: {', '.join(pi['mcp_servers']) or '-'}; jalankan: gh0st-ai mcp sync",
        warn_only=True)
    add("pi router provider", "gh0st-router" in pi["model_providers"],
        f"providers: {', '.join(pi['model_providers']) or '-'}; jalankan: gh0st-ai routing pi-sync",
        warn_only=True)
    router_api = router_state(paths)
    add("router API", router_api["healthy"],
        f"{router_api['url']} (service gh0st-router)", warn_only=True)

    failures = 0
    for status, name, detail in checks:
        mark = {"ok": "OK  ", "warn": "WARN", "FAIL": "FAIL"}[status]
        if status == "FAIL":
            failures += 1
        _out(f"[{mark}] {name:<18} {detail}")
    _out(f"\nRingkasan: {sum(1 for c in checks if c[0] == 'ok')} OK, "
         f"{sum(1 for c in checks if c[0] == 'warn')} WARN, {failures} FAIL")
    return 1 if failures else 0


def cmd_config(args: List[str]) -> int:
    sub = args[0] if args else "show"
    if sub == "show":
        paths = resolve_paths()
        _out(f"app dir     : {config_dir().parent}")
        _out(f"config dir  : {config_dir()}")
        for key in ("GH0ST_ROOT", "GH0ST_STATE", "LLAMA_HOME", "LLAMA_MODELS", "LLAMA_USER",
                    "HEX_DIR", "HEX_ENV", "HEX_PORT", "ROUTER_PORT", "ROUTER_ENDPOINT",
                    "BIN_DIR", "SV", "SVLOG_DIR", "PORT", "STATE_FILE"):
            _out(f"{key:<12}: {paths.get(key, '')}")
        _out(f"routing     : {config_dir() / 'routing' / 'routing.yaml'}")
        _out(f"models      : {config_dir() / 'ai' / 'models.yaml'}")
        _out(f"mcp         : {config_dir() / 'mcp' / 'servers.yaml'}")
        try:
            config = load_routing_config()
            _out(f"routing     : valid ({len(config.models)} model lokal, "
                 f"{len(config.cloud_models)} model cloud)")
        except ConfigError as exc:
            _out(f"routing     : ERROR {exc}")
        try:
            registry = load_registry(paths=paths)
            _out(f"mcp         : valid ({len(registry.servers)} server terdaftar)")
        except ConfigError as exc:
            _out(f"mcp         : ERROR {exc}")
        return 0
    if sub == "validate":
        ok = True
        try:
            load_routing_config()
            _out("routing config : OK")
            _out("model registry : OK")
        except ConfigError as exc:
            ok = False
            _err(f"routing/model config : {exc}")
        try:
            registry = load_registry(paths=resolve_paths())
            _out(f"mcp registry   : OK ({len(registry.servers)} server terdaftar)")
        except ConfigError as exc:
            ok = False
            _err(f"mcp registry   : {exc}")
        return 0 if ok else 1
    _err("pakai: gh0st-ai config [show|validate]")
    return 2


def _route_options(args: List[str]) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    opts: Dict[str, Any] = {}
    rest: List[str] = []
    value_flags = {"--category": "category", "--model": "model", "--tier": "tier"}
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--local-only":
            opts["local_only"] = True
        elif arg == "--json":
            opts["json"] = True
        elif arg in value_flags:
            if index + 1 >= len(args):
                return None, []
            opts[value_flags[arg]] = args[index + 1]
            index += 1
        elif arg == "--max-tokens":
            if index + 1 >= len(args) or not args[index + 1].isdigit():
                return None, []
            opts["max_tokens"] = int(args[index + 1])
            index += 1
        elif arg in ("-h", "--help"):
            return None, []
        else:
            rest.append(arg)
        index += 1
    return opts, rest


def cmd_routing(args: List[str]) -> int:
    if not args or args[0] in ("-h", "--help"):
        _out("pakai: gh0st-ai routing status|explain|test|serve|pi-sync|pi-unsync [opsi]")
        return 0 if args else 2
    sub = args[0]
    if sub == "pi-unsync":
        from integrations.pi_integration import remove_pi_router

        try:
            result = remove_pi_router()
        except ConfigError as exc:
            _err(str(exc))
            return 1
        _out(f"provider gh0st-router: {'dihapus' if result['provider_removed'] else 'tidak ada'}")
        _out(f"default router: {'dihapus' if result['default_cleared'] else 'tidak ada'}")
        return 0
    try:
        router = TaskRouter()
    except (ConfigError, RoutingError) as exc:
        _err(f"gagal memuat routing: {exc}")
        return 1

    if sub == "status":
        _out(json.dumps(router.status(), indent=2))
        return 0
    if sub == "serve":
        from integrations.routing.server import run_server

        host = "127.0.0.1"
        port = int(resolve_paths().get("ROUTER_PORT", "8090"))
        rest = args[1:]
        index = 0
        while index < len(rest):
            arg = rest[index]
            if arg == "--host" and index + 1 < len(rest):
                host = rest[index + 1]
                index += 2
                continue
            if arg == "--port" and index + 1 < len(rest) and rest[index + 1].isdigit():
                port = int(rest[index + 1])
                index += 2
                continue
            if arg in ("-h", "--help"):
                _out("pakai: gh0st-ai routing serve [--host 127.0.0.1] [--port 8090]")
                return 0
            _err(f"argumen serve tidak dikenal: {arg}")
            return 2
        try:
            return run_server(router, host=host, port=port)
        except ConfigError as exc:
            _err(str(exc))
            return 1
    if sub == "pi-sync":
        from integrations.pi_integration import sync_pi_router

        base_url = resolve_paths().get("ROUTER_ENDPOINT", "http://127.0.0.1:8090/v1")
        set_default = True
        rest = args[1:]
        index = 0
        while index < len(rest):
            arg = rest[index]
            if arg == "--base-url" and index + 1 < len(rest):
                base_url = rest[index + 1]
                index += 2
                continue
            if arg == "--keep-default":
                set_default = False
                index += 1
                continue
            if arg in ("-h", "--help"):
                _out("pakai: gh0st-ai routing pi-sync [--base-url URL] [--keep-default]")
                return 0
            _err(f"argumen pi-sync tidak dikenal: {arg}")
            return 2
        try:
            result = sync_pi_router(base_url, router.config, set_default=set_default)
        except ConfigError as exc:
            _err(str(exc))
            return 1
        _out(f"provider {result['provider']} -> {result['base_url']} ({result['models_file']})")
        _out(f"model: {', '.join(result['models'])}")
        if result["default_set"]:
            _out(f"default Pi: {result['default']} ({result['settings_file']})")
        else:
            _out("default Pi: dipertahankan (--keep-default)")
        return 0
    if sub in ("explain", "test"):
        opts, rest = _route_options(args[1:])
        if opts is None:
            _err("argumen routing tidak valid")
            return 2
        task = " ".join(rest).strip()
        if not task:
            _err(f"pakai: gh0st-ai routing {sub} [opsi] <task>")
            return 2
        request = RouteRequest(
            task=task,
            category=opts.get("category", ""),
            model=opts.get("model"),
            tier=opts.get("tier"),
            local_only=bool(opts.get("local_only")),
            max_tokens=opts.get("max_tokens"),
        )
        try:
            if sub == "explain":
                plan = router.explain(request)
                if opts.get("json"):
                    _out(json.dumps(plan, indent=2))
                else:
                    _out(f"kategori : {plan['category']}")
                    _out(f"tier     : {plan['tier']} (local-only={plan['local_only']})")
                    _out(f"alasan   : {plan['reason']}")
                    _out(f"provider : {', '.join(p['name'] + ' @ ' + mask_secret_url(p['endpoint']) for p in plan['providers']) or '-'}")
                    _out(f"capability: {', '.join(plan['capabilities']) or '-'}")
                return 0
            result = router.complete(request)
            if opts.get("json"):
                _out(json.dumps({
                    "tier": result.tier, "provider": result.provider, "model": result.model,
                    "category": result.category, "attempts": result.attempts,
                    "latency_ms": result.latency_ms, "usage": result.usage,
                    "content": result.content,
                }, indent=2))
            else:
                _out(f"[{result.tier} / {result.provider} / {result.model}]")
                _out(result.content)
            return 0
        except RoutingError as exc:
            _err(str(exc))
            if isinstance(exc, RoutingError) and getattr(exc, "errors", None):
                for item in exc.errors:
                    _err(f"  {item}")
            return 1
    _err(f"subperintah routing tidak dikenal: {sub}")
    return 2


def cmd_provider(args: List[str]) -> int:
    sub = args[0] if args else "list"
    try:
        config = load_routing_config()
    except ConfigError as exc:
        _err(str(exc))
        return 1
    if sub == "list":
        for tier in ("local", "cloud"):
            _out(f"Tier {tier} (transport aktif: {config.tier(tier).get('transport')}, "
                 f"enabled={config.tier(tier).get('enabled')}):")
            for transport, providers in (config.providers.get(tier) or {}).items():
                for provider in providers:
                    kind = "env" if provider.api_key_env else "none"
                    key_state = ("set" if os.environ.get(provider.api_key_env) else "unset") if provider.api_key_env else "-"
                    _out(f"  [{transport}] {provider.name} enabled={provider.enabled} "
                         f"model={provider.model} key_env={kind}({key_state}) "
                         f"endpoint={mask_secret_url(provider.endpoint)}")
        return 0
    if sub == "status":
        router = TaskRouter(config)
        for tier in ("local", "cloud"):
            for provider in config.providers_for(tier):
                try:
                    models = router.probe_provider(provider, timeout=10, required=(tier == "local"))
                    _out(f"{tier}/{provider.name}: SIAP models={', '.join(models) or '-'}")
                except RoutingError as exc:
                    _out(f"{tier}/{provider.name}: TIDAK TERSEDIA - {exc}")
        return 0
    _err("pakai: gh0st-ai provider [list|status]")
    return 2


def cmd_mcp(args: List[str]) -> int:
    if not args or args[0] in ("-h", "--help"):
        _out("pakai: gh0st-ai mcp list|status|enable <n>|disable <n>|start <n>|stop <n>|"
             "restart <n>|logs <n>|test <n>|sync")
        return 0 if args else 2
    sub = args[0]
    rest = args[1:]
    try:
        controller = MCPController()
    except ConfigError as exc:
        _err(str(exc))
        return 1
    try:
        if sub == "list":
            for item in controller.list_servers():
                desc = item["description"]
                if item.get("note"):
                    desc += f" [{item['note']}]"
                _out(f"{'*' if item['enabled'] else ' '} {item['name']:<16} "
                     f"kind={item['kind']:<12} {desc}")
            _out("\n(* = enabled; hanya server enabled yang disinkronkan ke Pi)")
            return 0
        if sub == "status":
            for row in controller.status():
                line = f"{row['name']:<16} enabled={str(row['enabled']):<5} kind={row['kind']}"
                if "process" in row:
                    proc = row["process"]
                    line += f" running={proc.get('running')} pid={proc.get('pid')}"
                if "health" in row:
                    line += f" health={'OK' if row['health']['ok'] else 'GAGAL'} "
                    line += f"({row['health']['detail']})"
                if "pi" in row:
                    line += f" pi_cmd={'OK' if row['pi']['command_found'] else 'TIDAK DITEMUKAN'}"
                _out(line)
            return 0
        if sub in ("enable", "disable", "start", "stop", "restart", "logs", "test"):
            if not rest:
                _err(f"pakai: gh0st-ai mcp {sub} <name>")
                return 2
            name = rest[0]
            if sub == "enable":
                result = controller.enable(name)
                _out(f"{name}: enabled. Pi sync: {result['pi_sync'].get('messages') or result['pi_sync'].get('message') or result['pi_sync']}")
                return 0
            if sub == "disable":
                result = controller.disable(name)
                _out(f"{name}: disabled. Pi sync: {result['pi_sync'].get('messages') or result['pi_sync'].get('message') or result['pi_sync']}")
                return 0
            if sub == "start":
                result = controller.start(name)
                if result.get("started") or result.get("already_running"):
                    _out(f"{name}: berjalan (pid {result.get('pid')})")
                    if result.get("health"):
                        _out(f"health: {result['health']}")
                    return 0
                _err(f"{name} gagal start: {result.get('error')}")
                return 1
            if sub == "stop":
                result = controller.stop(name)
                if result.get("stopped"):
                    _out(f"{name}: dihentikan (pid {result.get('pid')})")
                else:
                    _out(f"{name}: sudah berhenti")
                return 0
            if sub == "restart":
                result = controller.restart(name)
                start = result["start"]
                if start.get("started") or start.get("already_running"):
                    _out(f"{name}: restart OK (pid {start.get('pid')})")
                    return 0
                _err(f"{name} gagal restart: {start.get('error')}")
                return 1
            if sub == "logs":
                lines = int(rest[1]) if len(rest) > 1 and rest[1].isdigit() else 60
                _out(controller.logs(name, lines))
                return 0
            if sub == "test":
                result = controller.test(name)
                for check in result["checks"]:
                    _out(f"[{'OK' if check['ok'] else 'FAIL'}] {check['name']}: {check['detail']}")
                return 0 if result["ok"] else 1
        if sub == "sync":
            result = controller.sync_pi()
            if not result.get("synced"):
                _err(result.get("message") or "Pi tidak ditemukan")
                return 0
            for message in result.get("messages") or []:
                _out(message)
            for item in result.get("skipped") or []:
                _out(f"SKIP {item['name']}: {item['reason']}")
            return 0 if result.get("ok") else 1
        _err(f"subperintah mcp tidak dikenal: {sub}")
        return 2
    except MCPRegistryError as exc:
        _err(str(exc))
        return 1


def cmd_skills(args: List[str]) -> int:
    sub = args[0] if args else "list"
    if sub in ("-h", "--help"):
        _out("pakai: gh0st-ai skills [list|match <task>|show <name>|check]")
        return 0
    report = check_skills()
    if sub == "list":
        for item in report["skills"]:
            _out(f"{item['name']:<24} {item['lines']:>4} baris {item['bytes']:>6} B "
                 f"~{item['estimated_tokens']:>4} tok  {item['description'][:90]}")
        _out(f"\nTotal: {report['count']} skill, {report['total_lines']} baris, "
             f"{report['total_bytes']} byte, ~{report['estimated_tokens']} token")
        return 0
    if sub == "check":
        errors = 0
        for issue in report["issues"]:
            mark = "ERROR" if issue["level"] == "error" else "WARN"
            if issue["level"] == "error":
                errors += 1
            _out(f"[{mark}] {issue['path']}: {issue['message']}")
        _out(f"skills: {report['count']} OK, {errors} error, "
             f"{len(report['issues']) - errors} warning; "
             f"total {report['total_lines']} baris, ~{report['estimated_tokens']} token")
        return 0 if report["ok"] else 1
    if sub == "match":
        task = " ".join(args[1:]).strip()
        if not task:
            _err("pakai: gh0st-ai skills match <deskripsi tugas>")
            return 2
        matches = match_skills(task)
        if not matches:
            _out("Tidak ada skill lokal yang cocok. Muat manual dengan: pi --skill <path>")
            return 0
        for item in matches:
            _out(f"{item['name']:<24} skor={item['score']:<3} ~{item['estimated_tokens']} tok  "
                 f"{item['path']}")
            _out(f"  cocok: {', '.join(item['matched'])}; {item['description'][:120]}")
        return 0
    if sub == "show":
        if len(args) < 2:
            _err("pakai: gh0st-ai skills show <nama>")
            return 2
        _out(load_skill_text(args[1]))
        return 0
    _err("pakai: gh0st-ai skills [list|match <task>|show <name>|check]")
    return 2


def cmd_browser(args: List[str]) -> int:
    sub = args[0] if args else "status"
    if sub not in ("status", "check"):
        _err("pakai: gh0st-ai browser [status|check]")
        return 2
    paths = resolve_paths()
    diag = browser_diagnostics(paths)
    _out("Browser Automation (Selenium + Firefox + GeckoDriver)")
    _out(f"  firefox      : {diag['firefox']}")
    _out(f"  geckodriver  : {diag['geckodriver']}")
    _out(f"  selenium     : {diag['selenium']}")
    _out(f"  siap lokal   : {'ya' if diag['available'] else 'tidak'}")
    api = diag["api"]
    _out(f"  HexStrike API: {'terhubung' if api['reachable'] else 'tidak terhubung'} "
         f"({api['detail']})")
    if not diag["available"]:
        _out("\nPasang: sudo xbps-install -S firefox geckodriver; "
             "Selenium dipasang oleh setup HexStrike (requirements.txt).")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("help", "-h", "--help"):
        _out(USAGE)
        return 0 if args else 2
    command, rest = args[0], args[1:]
    handlers = {
        "status": cmd_status,
        "doctor": cmd_doctor,
        "config": cmd_config,
        "routing": cmd_routing,
        "provider": cmd_provider,
        "mcp": cmd_mcp,
        "skills": cmd_skills,
        "browser": cmd_browser,
    }
    handler = handlers.get(command)
    if handler is None:
        _err(f"perintah tidak dikenal: {command} (lihat: gh0st-ai help)")
        return 2
    try:
        return handler(rest)
    except ConfigError as exc:
        _err(str(exc))
        return 1
    except RoutingError as exc:
        _err(str(exc))
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
