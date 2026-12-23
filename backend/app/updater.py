from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

APP_VERSION = "0.3.0"
DEFAULT_GITHUB_REPO = "moses-fdo/sangeetham"


def _parse_version(raw: str) -> tuple[int, ...]:
    cleaned = raw.strip().lstrip("vV")
    nums = [int(p) for p in re.findall(r"\d+", cleaned)[:4]]
    return tuple(nums) if nums else (0,)


def _is_newer(latest: str, current: str) -> bool:
    lv = list(_parse_version(latest))
    cv = list(_parse_version(current))
    max_len = max(len(lv), len(cv))
    lv.extend([0] * (max_len - len(lv)))
    cv.extend([0] * (max_len - len(cv)))
    return tuple(lv) > tuple(cv)


def _normalize_repo(repo: str) -> str:
    cleaned = repo.strip().removeprefix("https://github.com/").removeprefix("http://github.com/")
    cleaned = cleaned.removesuffix(".git").strip("/")
    return cleaned


def check_github_update(repo: str | None = None) -> dict[str, Any]:
    target_repo = _normalize_repo(repo or DEFAULT_GITHUB_REPO)
    if not re.match(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$", target_repo):
        return {
            "ok": False,
            "current_version": APP_VERSION,
            "repo": target_repo,
            "update_available": False,
            "error": "Invalid GitHub repo format. Use owner/repo.",
        }

    api_url = f"https://api.github.com/repos/{target_repo}/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Sangeetham/{APP_VERSION}",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "current_version": APP_VERSION,
                "latest_version": APP_VERSION,
                "repo": target_repo,
                "update_available": False,
                "message": "No releases published on GitHub yet.",
                "html_url": f"https://github.com/{target_repo}/releases",
            }
        return {
            "ok": False,
            "current_version": APP_VERSION,
            "repo": target_repo,
            "update_available": False,
            "error": f"GitHub returned HTTP {exc.code}.",
        }
    except Exception:
        return {
            "ok": False,
            "current_version": APP_VERSION,
            "repo": target_repo,
            "update_available": False,
            "error": "Could not reach GitHub. Check your internet connection.",
        }

    tag = str(data.get("tag_name") or "").strip()
    latest_version = tag.lstrip("vV") or APP_VERSION
    assets = data.get("assets") or []

    picked_asset = None
    for a in assets:
        nm = str(a.get("name") or "").lower()
        if nm.endswith(".exe") and (
            "setup" in nm or "installer" in nm or "sangeetham" in nm or "sangeetham" in nm
        ):
            picked_asset = a
            break

    if not picked_asset:
        for a in assets:
            nm = str(a.get("name") or "").lower()
            if nm.endswith((".exe", ".msi")):
                picked_asset = a
                break

    return {
        "ok": True,
        "current_version": APP_VERSION,
        "latest_version": latest_version,
        "repo": target_repo,
        "update_available": _is_newer(latest_version, APP_VERSION),
        "release_name": str(data.get("name") or tag or f"v{latest_version}"),
        "notes": str(data.get("body") or "").strip()[:1200],
        "html_url": str(data.get("html_url") or f"https://github.com/{target_repo}/releases"),
        "asset_name": str(picked_asset.get("name")) if picked_asset else None,
        "asset_url": str(picked_asset.get("browser_download_url")) if picked_asset else None,
        "asset_size": int(picked_asset.get("size") or 0) if picked_asset else 0,
    }


def download_and_launch_installer(asset_url: str, asset_name: str) -> dict[str, Any]:
    if not asset_url.startswith("https://github.com/") and not asset_url.startswith(
        "https://objects.githubusercontent.com/"
    ):
        return {
            "ok": False,
            "error": "Only official GitHub release downloads are allowed.",
        }

    safe_name = Path(asset_name or "Sangeetham-Setup.exe").name
    if not safe_name.lower().endswith((".exe", ".msi")):
        return {
            "ok": False,
            "error": "Installer must be a .exe or .msi file.",
        }

    update_dir = Path(tempfile.gettempdir()) / "SangeethamUpdate"
    update_dir.mkdir(parents=True, exist_ok=True)
    dest = update_dir / safe_name

    req = urllib.request.Request(
        asset_url,
        headers={"User-Agent": f"Sangeetham/{APP_VERSION}"},
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp, dest.open("wb") as out:
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                out.write(chunk)
    except Exception as exc:
        return {"ok": False, "error": f"Download failed: {exc}"}

    try:
        if os.name == "nt":
            os.startfile(str(dest))
        else:
            return {
                "ok": True,
                "downloaded_path": str(dest),
                "message": f"Downloaded to {dest}. Open it manually to install.",
            }
    except Exception as exc:
        return {
            "ok": True,
            "downloaded_path": str(dest),
            "message": f"Downloaded to {dest}, but could not auto-launch ({exc}).",
        }

    return {
        "ok": True,
        "downloaded_path": str(dest),
        "launched": True,
        "message": f"Installer launched ({safe_name}). Follow the prompt to finish updating.",
    }
