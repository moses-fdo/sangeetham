from __future__ import annotations

import glob
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN_PY = ROOT / "backend" / "app" / "main.py"
STATE_PY = ROOT / "backend" / "app" / "state.py"
DIST_ASSETS = ROOT / "frontend" / "dist" / "assets"


def _route_patterns() -> list[tuple[str, re.Pattern[str]]]:
    src = MAIN_PY.read_text(encoding="utf-8")
    out: list[tuple[str, re.Pattern[str]]] = []
    for m in re.finditer(r'@app\.(get|post|put|patch|delete)\(\s*"([^"]+)"', src):
        method = m.group(1).upper()
        pattern = re.sub(r"\{[^}]+\}", r"[^/?]+", m.group(2))
        out.append((method, re.compile(f"^{pattern}$")))
    return out


def test_frontend_ws_commands_exist_in_backend() -> None:
    state_src = STATE_PY.read_text(encoding="utf-8")
    backend_cmds = set(re.findall(r'if name == "([^"]+)"', state_src))
    assert backend_cmds, "No handle_command branches found in state.py"

    mismatches: list[str] = []
    for js_path in sorted(glob.glob(str(DIST_ASSETS / "*.js"))):
        name = os.path.basename(js_path)
        src = Path(js_path).read_text(encoding="utf-8")
        for m in re.finditer(r'(?:sendCmd|sendCommand)\(\s*["\']([a-z_]+)["\']', src):
            cmd = m.group(1)
            if cmd not in backend_cmds:
                line_no = src[: m.start()].count("\n") + 1
                mismatches.append(f"{name}:{line_no} -> {cmd}")

    assert not mismatches, "Unknown WS commands in frontend/dist/assets:\n" + "\n".join(mismatches)


def test_frontend_api_routes_exist_in_backend() -> None:
    routes = _route_patterns()
    fetch_re = re.compile(
        r'fetch\(\s*([`"\'])(/api/v1/[^`"\'?]+)(?:\?[^`"\']*)?\1(?:\s*,\s*\{([^}]{0,220}))?'
    )
    missing: list[str] = []
    for js_path in sorted(glob.glob(str(DIST_ASSETS / "*.js"))):
        name = os.path.basename(js_path)
        src = Path(js_path).read_text(encoding="utf-8")
        for m in fetch_re.finditer(src):
            raw_path = re.sub(r"\$\{[^}]+\}", "X", m.group(2)).rstrip("/")
            if raw_path.endswith("X") and not raw_path.endswith("/X"):
                raw_path = raw_path[:-1]
            if not raw_path.startswith("/api/v1/"):
                continue
            opts = m.group(3) or ""
            mm = re.search(r'method\s*:\s*["\']([A-Z]+)["\']', opts, re.I)
            method = mm.group(1).upper() if mm else "GET"
            if not any(rm == method and rp.match(raw_path) for rm, rp in routes):
                line_no = src[: m.start()].count("\n") + 1
                missing.append(f"{name}:{line_no} -> {method} {raw_path}")

    assert not missing, "Missing API routes called from frontend/dist/assets:\n" + "\n".join(missing)
