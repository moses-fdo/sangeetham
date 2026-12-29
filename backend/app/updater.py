from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

APP_VERSION = "1.2.0"
DEFAULT_GITHUB_REPO = "moses-fdo/sangeetham"
MAX_INSTALLER_BYTES = 600 * 1024 * 1024  # 600 MB safety cap


def _parse_version(raw: str) -> tuple[tuple[int, ...], int, int]:
    cleaned = raw.strip().lstrip("vV")
    m = re.match(r"^(\d+(?:\.\d+)*)(?:-([A-Za-z]+)\.?(\d+)?)?", cleaned)
    if not m:
        nums = [int(p) for p in re.findall(r"\d+", cleaned)[:3]]
        return (tuple(nums) if nums else (0,), 1, 0)
    core = tuple(int(p) for p in m.group(1).split(".")[:3])
    pre_label = m.group(2)
    pre_num = int(m.group(3)) if m.group(3) else 0
    # Final releases (1) always sort newer than pre-releases (0) of the same core version.
    is_final = 0 if pre_label else 1
    return (core, is_final, pre_num)


def _is_newer(latest: str, current: str) -> bool:
    lcore, lfinal, lpre = _parse_version(latest)
    ccore, cfinal, cpre = _parse_version(current)
    lv = list(lcore)
    cv = list(ccore)
    max_len = max(len(lv), len(cv))
    lv.extend([0] * (max_len - len(lv)))
    cv.extend([0] * (max_len - len(cv)))
    return (tuple(lv), lfinal, lpre) > (tuple(cv), cfinal, cpre)


def _normalize_repo(repo: str) -> str:
    cleaned = repo.strip().removeprefix("https://github.com/").removeprefix("http://github.com/")
    cleaned = cleaned.removesuffix(".git").strip("/")
    return cleaned


def is_valid_repo(repo: str) -> bool:
    return bool(re.match(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$", _normalize_repo(repo)))


def _is_allowed_release_url(url: str, repo: str) -> bool:
    normalized = _normalize_repo(repo)
    allowed_prefixes = (
        f"https://github.com/{normalized}/releases/download/",
        "https://objects.githubusercontent.com/",
    )
    return url.startswith(allowed_prefixes)


def _fetch_expected_sha256(assets: list[dict[str, Any]], target_name: str) -> str | None:
    checksum_asset = None
    for a in assets:
        nm = str(a.get("name") or "").lower()
        if nm in ("sha256sums.txt", "checksums.txt", f"{target_name.lower()}.sha256"):
            checksum_asset = a
            break
    if not checksum_asset:
        return None
    url = str(checksum_asset.get("browser_download_url") or "")
    if not url.startswith("https://github.com/"):
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"Sangeetham/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            text = resp.read(65536).decode("utf-8", errors="ignore")
        for line in text.splitlines():
            parts = line.strip().split()
            if not parts:
                continue
            digest = parts[0].lower()
            if not re.match(r"^[0-9a-f]{64}$", digest):
                continue
            if len(parts) == 1 or parts[-1].lstrip("*").lower() == target_name.lower():
                return digest
    except Exception:
        return None
    return None


def _pick_release_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    # Prefer Lite installers for auto-update so users don't re-download bundled videos/fonts.
    for a in assets:
        nm = str(a.get("name") or "").lower()
        if nm.endswith(".exe") and "lite" in nm and (
            "setup" in nm or "installer" in nm or "sangeetham" in nm
        ):
            return a
    for a in assets:
        nm = str(a.get("name") or "").lower()
        if nm.endswith(".exe") and (
            "setup" in nm or "installer" in nm or "sangeetham" in nm
        ):
            return a
    for a in assets:
        nm = str(a.get("name") or "").lower()
        if nm.endswith((".exe", ".msi")):
            return a
    return None


def check_github_update(repo: str | None = None) -> dict[str, Any]:
    target_repo = _normalize_repo(repo or DEFAULT_GITHUB_REPO)
    if not is_valid_repo(target_repo):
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
            data = json.loads(resp.read(2 * 1024 * 1024).decode("utf-8"))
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
    picked_asset = _pick_release_asset(assets)
    asset_name = str(picked_asset.get("name")) if picked_asset else None
    sha256 = _fetch_expected_sha256(assets, asset_name) if asset_name else None

    return {
        "ok": True,
        "current_version": APP_VERSION,
        "latest_version": latest_version,
        "repo": target_repo,
        "update_available": _is_newer(latest_version, APP_VERSION),
        "release_name": str(data.get("name") or tag or f"v{latest_version}"),
        "notes": str(data.get("body") or "").strip()[:1200],
        "html_url": str(data.get("html_url") or f"https://github.com/{target_repo}/releases"),
        "asset_name": asset_name,
        "asset_url": str(picked_asset.get("browser_download_url")) if picked_asset else None,
        "asset_size": int(picked_asset.get("size") or 0) if picked_asset else 0,
        "sha256": sha256,
    }


def download_and_launch_installer(
    asset_url: str | None = None,
    asset_name: str | None = None,
    repo: str | None = None,
    expected_sha256: str | None = None,
    auto_launch: bool = True,
) -> dict[str, Any]:
    target_repo = _normalize_repo(repo or DEFAULT_GITHUB_REPO)
    if not is_valid_repo(target_repo):
        return {"ok": False, "error": "Invalid update repository."}

    # Always verify the release asset directly against GitHub's release API
    # rather than blindly trusting a client-supplied URL.
    latest = check_github_update(repo=target_repo)
    if not latest.get("ok"):
        return {"ok": False, "error": latest.get("error") or "Could not verify release."}

    verified_url = str(latest.get("asset_url") or "")
    verified_name = str(latest.get("asset_name") or "")
    verified_sha = str(latest.get("sha256") or expected_sha256 or "").lower().strip()

    if not verified_url or not verified_name:
        return {"ok": False, "error": "No installer asset found in the latest official release."}

    if asset_url and asset_url != verified_url:
        return {
            "ok": False,
            "error": "Installer URL does not match the official latest GitHub release.",
        }

    if not _is_allowed_release_url(verified_url, target_repo):
        return {
            "ok": False,
            "error": "Only official GitHub release downloads for this repository are allowed.",
        }

    safe_name = Path(verified_name).name
    if not safe_name.lower().endswith((".exe", ".msi")):
        return {"ok": False, "error": "Installer must be a .exe or .msi file."}

    update_dir = Path(tempfile.gettempdir()) / "SangeethamUpdate"
    update_dir.mkdir(parents=True, exist_ok=True)
    dest = update_dir / safe_name

    req = urllib.request.Request(
        verified_url,
        headers={"User-Agent": f"Sangeetham/{APP_VERSION}"},
    )

    hasher = hashlib.sha256()
    downloaded = 0
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            cl = resp.headers.get("Content-Length")
            if cl and cl.isdigit() and int(cl) > MAX_INSTALLER_BYTES:
                return {"ok": False, "error": "Installer exceeds maximum allowed size."}
            with dest.open("wb") as out:
                while True:
                    chunk = resp.read(262144)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_INSTALLER_BYTES:
                        raise RuntimeError("Installer exceeded maximum allowed size.")
                    hasher.update(chunk)
                    out.write(chunk)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        return {"ok": False, "error": f"Download failed: {exc}"}

    actual_sha = hasher.hexdigest().lower()
    if not verified_sha:
        dest.unlink(missing_ok=True)
        return {
            "ok": False,
            "error": "Release is missing a SHA-256 checksum file. Download deleted for safety.",
        }
    if actual_sha != verified_sha:
        dest.unlink(missing_ok=True)
        return {
            "ok": False,
            "error": "Installer integrity check (SHA-256) failed. Download deleted.",
        }

    if not auto_launch:
        return {
            "ok": True,
            "staged": True,
            "downloaded_path": str(dest),
            "launched": False,
            "sha256": actual_sha,
            "checksum_verified": bool(verified_sha),
            "message": f"Update downloaded and verified ({safe_name}). Restart Sangeetham to apply it.",
        }

    try:
        if os.name == "nt":
            os.startfile(str(dest))
        else:
            return {
                "ok": True,
                "downloaded_path": str(dest),
                "sha256": actual_sha,
                "checksum_verified": bool(verified_sha),
                "message": f"Downloaded to {dest}. Open it manually to install.",
            }
    except Exception as exc:
        return {
            "ok": True,
            "downloaded_path": str(dest),
            "sha256": actual_sha,
            "checksum_verified": bool(verified_sha),
            "message": f"Downloaded to {dest}, but could not auto-launch ({exc}).",
        }

    return {
        "ok": True,
        "downloaded_path": str(dest),
        "launched": True,
        "sha256": actual_sha,
        "checksum_verified": bool(verified_sha),
        "message": f"Installer launched ({safe_name}). Follow the prompt to finish updating.",
    }


def launch_silent_update_and_restart(installer_path: str) -> dict[str, Any]:
    """Launch a staged NSIS installer silently (/S) and relaunch Sangeetham afterward."""
    import subprocess

    update_dir = (Path(tempfile.gettempdir()) / "SangeethamUpdate").resolve()
    dest = Path(installer_path).resolve()
    try:
        dest.relative_to(update_dir)
    except ValueError:
        return {"ok": False, "error": "Invalid staged installer path."}
    if not dest.exists() or dest.suffix.lower() != ".exe":
        return {"ok": False, "error": "Staged installer not found."}

    if os.name != "nt":
        return {"ok": False, "error": "Silent auto-update restart is supported on Windows only."}

    local_app = Path(os.environ.get("LOCALAPPDATA") or "")
    install_dir = local_app / "Sangeetham"
    relaunch_candidates = [
        install_dir / "sangeetham-desktop.exe",
        install_dir / "Sangeetham.exe",
    ]
    relaunch_exe = next((p for p in relaunch_candidates if p.exists()), install_dir / "sangeetham-desktop.exe")

    ps_inst = str(dest).replace("'", "''")
    ps_app = str(relaunch_exe).replace("'", "''")
    ps_script = (
        "Start-Sleep -Milliseconds 1200; "
        "Get-Process -Name 'sangeetham-desktop','sangeetham-backend','Sangeetham' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; "
        "Start-Sleep -Milliseconds 500; "
        f"$p = Start-Process -FilePath '{ps_inst}' -ArgumentList '/S' -Wait -PassThru; "
        f"if (Test-Path '{ps_app}') {{ Start-Process -FilePath '{ps_app}' }}"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
        subprocess, "DETACHED_PROCESS", 0x00000008
    )
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            creationflags=creationflags,
            close_fds=True,
        )
    except Exception as exc:
        return {"ok": False, "error": f"Failed to start silent updater: {exc}"}

    return {"ok": True, "restarting": True, "installer": str(dest)}
