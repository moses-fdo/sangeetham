from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import db, main, updater  # noqa: E402
from app.seed import seed_database  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "test_contract.db"
    conn = db.get_connection(test_db)
    db.init_db(conn)
    seed_database(conn, force_demo=True)
    monkeypatch.setattr(main, "_conn", conn)
    monkeypatch.setattr(main, "_session", None)
    monkeypatch.setattr(main, "_aligner", None)
    monkeypatch.setattr(main, "_audio_engine", None)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    conn.close()


def test_frontend_api_routes_all_exist() -> None:
    """Ensure every /api/v1/... path called by the frontend bundle exists in FastAPI."""
    route_paths = {getattr(r, "path", "") for r in main.app.routes}

    def norm(p: str) -> str:
        p = re.sub(r"\$\{[^}]*\}", "{x}", p)
        p = p.split("?")[0]
        p = re.sub(r"\{[^}]+\}", "{x}", p)
        return p.rstrip("/")

    norm_routes = {norm(r) for r in route_paths if r.startswith("/api/v1/")}

    dist_assets = PROJECT_ROOT / "frontend" / "dist" / "assets"
    js_files = list(dist_assets.glob("index-*.js")) + [
        dist_assets / "window-controls.js",
        dist_assets / "onboarding-wizard.js",
        dist_assets / "stage-media-controls.js",
    ]
    checked = 0
    missing = []
    for jf in js_files:
        if not jf.exists():
            continue
        text = jf.read_text(encoding="utf-8")
        for call in sorted(set(re.findall(r"/api/v1/[a-zA-Z0-9_/\-${}?=&.]*", text))):
            checked += 1
            if call.endswith("/"):
                if any(r.startswith(call) for r in route_paths):
                    continue
                if call in ("/api/v1/backgrounds/photos/", "/api/v1/backgrounds/videos/") and "/api/v1/backgrounds/{kind}/{filename:path}" in route_paths:
                    continue
                missing.append((jf.name, call))
                continue
            nc = norm(call)
            if nc in norm_routes:
                continue
            # Handle template strings like /api/v1/songs/${id}
            prefix = call.split("${")[0].rstrip("/")
            if "${" in call and any(nr.startswith(prefix + "/{x}") for nr in norm_routes):
                continue
            # Handle /api/v1/updates/check${qs}
            if re.match(r"^/api/v1/updates/check\$\{", call) and "/api/v1/updates/check" in norm_routes:
                continue
            missing.append((jf.name, call))

    assert checked >= 20
    assert not missing, f"Frontend calls missing in backend: {missing}"


def test_branding_and_manifest_clean() -> None:
    dist = PROJECT_ROOT / "frontend" / "dist"
    index_html = (dist / "index.html").read_text(encoding="utf-8")
    assert "Sangeetham (Sangeetham)" not in index_html

    manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest.get("icons") or []) >= 2
    for icon in manifest["icons"]:
        icon_file = dist / icon["src"].lstrip("/")
        assert icon_file.exists(), f"Missing manifest icon: {icon_file}"

    js = next((dist / "assets").glob("index-*.js")).read_text(encoding="utf-8")
    assert re.search(r"asaph", js, re.I) is None
    assert 'children:oe||"Sangeetham"' not in js
    assert "sg-church-tag" in js

    wc = (dist / "assets" / "window-controls.js").read_text(encoding="utf-8")
    assert "renameBrandToSangeetham" not in wc
    assert "/api/v1/updates/check" in wc
    assert "launch_uninstaller" in wc


def test_envelopes_and_previously_missing_endpoints(client: TestClient, tmp_path: Path) -> None:
    # Songs & categories include Tamil/English counts
    songs_resp = client.get("/api/v1/songs")
    assert songs_resp.status_code == 200
    sdata = songs_resp.json()
    assert sdata["total_count"] >= 3
    assert sdata["tamil_count"] >= 1
    assert "english_count" in sdata

    cats = client.get("/api/v1/songs/categories").json()
    assert isinstance(cats["categories"], list)
    assert cats["total_count"] == sdata["total_count"]

    # Active service includes nested `service` key
    svc = client.get("/api/v1/services/active").json()
    assert "service" in svc and svc["service"]["id"]

    # Standby export
    exp = client.get(f"/api/v1/services/{svc['service']['id']}/standby/export")
    assert exp.status_code == 200
    assert "text/plain" in exp.headers.get("content-type", "")

    # Aliases envelope
    al = client.get("/api/v1/aliases").json()
    assert isinstance(al["items"], list)

    # Song notes persistence
    song_id = sdata["items"][0]["id"]
    rn = client.put(f"/api/v1/songs/{song_id}/notes", json={"notes": "Transpose +2"})
    assert rn.status_code == 200
    assert client.get(f"/api/v1/songs/{song_id}").json()["notes"] == "Transpose +2"

    # Song format GET & import-format POST
    fmt = client.get(f"/api/v1/songs/{song_id}/format")
    assert fmt.status_code == 200 and "title:" in fmt.json()["text"]
    imp = client.post("/api/v1/songs/import-format", json={"text": fmt.json()["text"]})
    assert imp.status_code == 200 and imp.json()["ok"] is True

    # Bible books, passage (must include `items` for Operator & Mobile Remote), search & parse-reference
    bb = client.get("/api/v1/bible/books?translation=KJV")
    assert bb.status_code == 200 and isinstance(bb.json().get("items"), list)
    bp = client.get("/api/v1/bible/passage?translation=KJV&book=43&chapter=3")
    assert bp.status_code == 200 and isinstance(bp.json().get("items"), list)
    bs = client.get("/api/v1/bible/search?q=John%203:16&translation=KJV")
    assert bs.status_code == 200 and "items" in bs.json()
    pr = client.post("/api/v1/recognition/parse-reference", json={"text": "John 3:16"})
    assert pr.status_code == 200
    assert pr.json()["matched"] is True
    assert pr.json()["result"]["book_number"] == 43

    # Recognition simulate
    sim = client.post("/api/v1/recognition/simulate", json={"text": "அல்லேலூயா துதி பாடுவேன்"})
    assert sim.status_code == 200 and "action" in sim.json()

    # Audio routing & reset-usage
    ar = client.put("/api/v1/audio/routing", json={"active_source": "pastor", "budget_inr": 250})
    assert ar.status_code == 200
    assert ar.json()["active_source"] == "pastor"
    assert ar.json()["budget_inr"] == 250.0
    assert client.post("/api/v1/audio/reset-usage").status_code == 200

    # Background folders add/list/delete
    folder = tmp_path / "bgs"
    folder.mkdir()
    add = client.post("/api/v1/backgrounds/folders", json={"path": str(folder), "kind": "auto"})
    assert add.status_code == 200 and len(add.json()["items"]) == 1
    fid = add.json()["items"][0]["id"]
    rem = client.delete(f"/api/v1/backgrounds/folders/{fid}")
    assert rem.status_code == 200 and len(rem.json()["items"]) == 0

    # Session pairing & rotate
    p1 = client.get("/api/v1/session/pairing")
    assert p1.status_code == 200 and len(p1.json()["session_code"]) == 4
    p2 = client.post("/api/v1/session/pairing/rotate")
    assert p2.status_code == 200 and len(p2.json()["session_code"]) == 4

    # Updates repo validation
    assert client.put("/api/v1/updates/repo", json={"repo": "not a repo!!"}).status_code == 400
    assert client.put("/api/v1/updates/repo", json={"repo": "moses-fdo/sangeetham"}).status_code == 200

    # Engine status is honest (not fake online: True when unconfigured/stopped)
    st = client.get("/api/v1/state").json()
    assert st["engine_status"]["online"] is False

    # Settings validates color hex
    assert client.post("/api/v1/settings", json={"display_text_color_override": "not-a-color"}).status_code == 400


def test_security_guards_and_updater_protection(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # Simulate non-loopback LAN client
    monkeypatch.setattr(main, "_is_loopback", lambda req: False)

    assert client.get("/api/v1/pairing").status_code == 403
    assert client.get("/api/v1/admin/export-db").status_code == 403
    assert client.post("/api/v1/admin/delete-all-data", json={"confirm": "DELETE_ALL_DATA"}).status_code == 403
    assert client.post("/api/v1/settings", json={"display_lang": "ta"}).status_code == 403
    assert client.post("/api/v1/command", json={"role": "operator", "command": "next_line"}).status_code == 403
    assert client.post("/api/v1/songs/download-catalog", json={"url": "https://evil.example.com/songs.json"}).status_code == 403

    # Re-enable loopback and verify SSRF / untrusted updater URL rejection
    monkeypatch.setattr(main, "_is_loopback", lambda req: True)
    assert client.post("/api/v1/songs/download-catalog", json={"url": "https://evil.example.com/songs.json"}).status_code == 400

    monkeypatch.setattr(
        updater,
        "check_github_update",
        lambda repo=None: {
            "ok": True,
            "asset_name": "Sangeetham-Setup.exe",
            "asset_url": "https://github.com/moses-fdo/sangeetham/releases/download/v0.4.0/Sangeetham-Setup.exe",
            "sha256": None,
        },
    )
    bad = updater.download_and_launch_installer(
        asset_url="https://github.com/attacker/malware/releases/download/v1/evil.exe",
        asset_name="evil.exe",
    )
    assert bad["ok"] is False
    assert "does not match" in bad["error"]

    # Oversized PPTX rejected
    big_bytes = b"0" * (main.MAX_PPTX_BYTES + 10)
    r = client.post(
        "/api/v1/songs/import-pptx",
        files={"file": ("big.pptx", big_bytes, "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
    )
    assert r.status_code == 413


def test_logo_upload_and_bg_speed_sync(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    from PIL import Image

    monkeypatch.setattr(main, "_logo_file_path", lambda: tmp_path / "church_logo.png")

    # Reject truncated/oversized data URL instead of silently corrupting it
    big_url = "data:image/png;base64," + ("A" * 2_600_000)
    bad = client.post(
        "/api/v1/command",
        json={"role": "operator", "command": "set_display_style", "payload": {"display_logo": big_url}},
    )
    assert bad.status_code == 400
    assert bad.json()["detail"] == "logo_too_large"

    # Real multipart PNG upload succeeds & serves back cleanly
    buf = io.BytesIO()
    Image.new("RGBA", (300, 200), (45, 160, 148, 255)).save(buf, format="PNG")
    up = client.post(
        "/api/v1/display/logo",
        files={"file": ("logo.png", buf.getvalue(), "image/png")},
    )
    assert up.status_code == 200 and up.json()["ok"] is True
    assert up.json()["url"].startswith("/api/v1/display/logo?v=")

    dl = client.get("/api/v1/display/logo")
    assert dl.status_code == 200 and dl.headers["content-type"] == "image/png"

    # Delete logo cleans up
    rm = client.delete("/api/v1/display/logo")
    assert rm.status_code == 200
    assert client.get("/api/v1/display/logo").status_code == 404

    # Video speed persists & clamps to [0.25, 2.0]
    sp = client.post(
        "/api/v1/command",
        json={"role": "operator", "command": "set_display_style", "payload": {"display_bg_speed": 1.5}},
    )
    assert sp.status_code == 200
    assert client.get("/api/v1/state").json()["display_bg_speed"] == 1.5
    client.post(
        "/api/v1/command",
        json={"role": "operator", "command": "set_display_style", "payload": {"display_bg_speed": 9.0}},
    )
    assert client.get("/api/v1/state").json()["display_bg_speed"] == 2.0

    # Aspect ratio validates & persists
    assert client.post(
        "/api/v1/command",
        json={"role": "operator", "command": "set_display_style", "payload": {"display_aspect_ratio": "99:1"}},
    ).status_code == 400
    ar = client.post(
        "/api/v1/command",
        json={"role": "operator", "command": "set_display_style", "payload": {"display_aspect_ratio": "4:3"}},
    )
    assert ar.status_code == 200
    assert client.get("/api/v1/state").json()["display_aspect_ratio"] == "4:3"

    # Text color override validates & persists
    assert client.post(
        "/api/v1/command",
        json={"role": "operator", "command": "set_display_style", "payload": {"display_text_color_override": "not-hex"}},
    ).status_code == 400
    tc = client.post(
        "/api/v1/command",
        json={"role": "operator", "command": "set_display_style", "payload": {"display_text_color_override": "#FFD166"}},
    )
    assert tc.status_code == 200
    assert client.get("/api/v1/state").json()["display_text_color_override"] == "#FFD166"
