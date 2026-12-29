from __future__ import annotations

import io
import os
import random
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .config import USER_ASSETS_DIR

BACKGROUNDS_DIR = (
    USER_ASSETS_DIR / "resources" / "backgrounds"
    if (USER_ASSETS_DIR / "resources" / "backgrounds").exists()
    else USER_ASSETS_DIR / "backgrounds"
)
VIDEOS_DIR = BACKGROUNDS_DIR / "videos"
PHOTOS_DIR = BACKGROUNDS_DIR / "photos"

VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v"}
PHOTO_EXTS = {".png", ".webp", ".jpeg", ".jpg", ".avif"}
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP", "AVIF", "GIF", "BMP"}

RECOMMENDED_BG_SIZES: list[dict[str, Any]] = [
    {"label": "HD (720p)", "width": 1280, "height": 720, "aspect": "16:9", "format": "webp"},
    {"label": "Full HD (1080p)", "width": 1920, "height": 1080, "aspect": "16:9", "format": "webp"},
    {"label": "4K UHD (2160p)", "width": 3840, "height": 2160, "aspect": "16:9", "format": "webp"},
]

_EXTRA_FOLDERS: list[dict[str, str]] = []
_IMAGE_META_CACHE: dict[tuple[str, float, int], dict[str, Any]] = {}


def set_extra_bg_folders(folders: list[dict[str, str]]) -> None:
    global _EXTRA_FOLDERS
    cleaned: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for f in folders:
        fid = str(f.get("id") or "").strip()
        raw_path = str(f.get("path") or "").strip()
        kind = str(f.get("kind") or "auto").strip().lower()
        if kind not in ("auto", "video", "photo"):
            kind = "auto"
        if not fid or not raw_path or fid in seen_ids:
            continue
        seen_ids.add(fid)
        cleaned.append({"id": fid, "path": raw_path, "kind": kind})
    _EXTRA_FOLDERS = cleaned


def get_extra_bg_folders() -> list[dict[str, str]]:
    return list(_EXTRA_FOLDERS)


def get_recommended_sizes() -> list[dict[str, Any]]:
    return list(RECOMMENDED_BG_SIZES)


def get_image_metadata(path: Path) -> dict[str, Any]:
    """Return lightweight cached image dimensions, format, and size in bytes."""
    try:
        st = path.stat()
        key = (str(path), st.st_mtime, st.st_size)
        if key in _IMAGE_META_CACHE:
            return _IMAGE_META_CACHE[key]
        meta: dict[str, Any] = {"size_bytes": st.st_size}
        try:
            from PIL import Image

            with Image.open(path) as img:
                w, h = img.size
                meta["width"] = int(w)
                meta["height"] = int(h)
                meta["format"] = str(img.format or path.suffix.lstrip(".")).lower()
        except Exception:
            meta["format"] = path.suffix.lstrip(".").lower()
        _IMAGE_META_CACHE[key] = meta
        return meta
    except OSError:
        return {}


def validate_background_image(
    path: Path,
    max_bytes: int = 25 * 1024 * 1024,
    min_dim: int = 320,
    max_dim: int = 7680,
) -> tuple[bool, str | None]:
    """Validate file size, actual image format (not just extension), and dimensions."""
    try:
        size = path.stat().st_size
    except OSError:
        return False, "File could not be read."
    if size <= 0:
        return False, "File is empty."
    if size > max_bytes:
        return False, f"File exceeds maximum size of {max_bytes // (1024 * 1024)} MB."
    try:
        from PIL import Image

        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            fmt = str(img.format or "").upper()
            if fmt not in ALLOWED_IMAGE_FORMATS:
                return False, f"Unsupported image format: {fmt or 'unknown'}."
            w, h = img.size
            if w < min_dim or h < min_dim:
                return False, f"Image too small ({w}x{h}). Minimum is {min_dim}px."
            if w > max_dim or h > max_dim:
                return False, f"Image too large ({w}x{h}). Maximum is {max_dim}px."
    except Exception:
        return False, "Invalid or corrupted image file."
    return True, None


def optimize_background_image(
    path: Path,
    max_width: int = 1920,
    max_height: int = 1080,
    fmt: str | None = None,
    quality: int = 82,
) -> tuple[bytes, str]:
    """Resize and optionally re-encode a background image using Pillow."""
    from PIL import Image, ImageOps

    target_fmt = (fmt or "").strip().lower()
    if target_fmt not in ("webp", "jpeg", "jpg", "png"):
        target_fmt = ""

    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if max_width > 0 and max_height > 0:
            img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        out_fmt = target_fmt or str(img.format or "jpeg").lower()
        if out_fmt == "jpg":
            out_fmt = "jpeg"

        if out_fmt == "webp":
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            img.save(buf, format="WEBP", quality=max(30, min(95, quality)), method=4)
            media_type = "image/webp"
        elif out_fmt == "png":
            img.save(buf, format="PNG", optimize=True)
            media_type = "image/png"
        else:
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGB")
            img.save(buf, format="JPEG", quality=max(30, min(95, quality)), optimize=True)
            media_type = "image/jpeg"

        return buf.getvalue(), media_type


def list_backgrounds() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    for kind, folder, exts in (
        ("videos", VIDEOS_DIR, VIDEO_EXTS),
        ("photos", PHOTOS_DIR, PHOTO_EXTS),
    ):
        if not folder.exists() or not folder.is_dir():
            continue
        for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if not path.is_file() or path.suffix.lower() not in exts:
                continue
            rkey = os.path.normcase(str(path.resolve()))
            if rkey in seen_paths:
                continue
            seen_paths.add(rkey)
            safe_name = quote(path.name)
            item_kind = "video" if kind == "videos" else "photo"
            entry_item: dict[str, Any] = {
                "id": f"bg:{kind}/{path.name}",
                "kind": item_kind,
                "filename": path.name,
                "url": f"/api/v1/backgrounds/{kind}/{safe_name}",
                "source": "default",
            }
            if item_kind == "photo":
                entry_item.update(get_image_metadata(path))
            else:
                try:
                    entry_item["size_bytes"] = path.stat().st_size
                except OSError:
                    pass
            items.append(entry_item)

    for entry in _EXTRA_FOLDERS:
        folder = Path(entry["path"])
        if not folder.exists() or not folder.is_dir():
            continue
        allowed_kind = entry["kind"]
        exts = (
            VIDEO_EXTS
            if allowed_kind == "video"
            else (PHOTO_EXTS if allowed_kind == "photo" else VIDEO_EXTS | PHOTO_EXTS)
        )
        for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if not path.is_file() or path.suffix.lower() not in exts:
                continue
            rkey = os.path.normcase(str(path.resolve()))
            if rkey in seen_paths:
                continue
            seen_paths.add(rkey)
            ext = path.suffix.lower()
            item_kind = "video" if ext in VIDEO_EXTS else "photo"
            safe_name = quote(path.name)
            entry_item = {
                "id": f"bgx:{entry['id']}/{path.name}",
                "kind": item_kind,
                "filename": path.name,
                "url": f"/api/v1/backgrounds/extra/{entry['id']}/{safe_name}",
                "source": entry["id"],
            }
            if item_kind == "photo":
                entry_item.update(get_image_metadata(path))
            else:
                try:
                    entry_item["size_bytes"] = path.stat().st_size
                except OSError:
                    pass
            items.append(entry_item)

    return items


def pick_random_background(exclude_url: str = "") -> dict[str, Any] | None:
    items = list_backgrounds()
    if not items:
        return None
    if len(items) > 1 and exclude_url:
        filtered = [it for it in items if it["url"] != exclude_url]
        if filtered:
            return random.choice(filtered)
    return random.choice(items)


# Backwards-compatible mapping from v1.0.0 Pixabay filenames to v1.2.0 names
LEGACY_VIDEO_ALIASES: dict[str, str] = {
    "107308-676158771_medium.mp4": "purple-spiral-tunnel.mp4",
    "12902-242487547_medium.mp4": "blue-grid-wave.mp4",
    "150150-797999302_medium.mp4": "white-snow-particles.mp4",
    "153957-806571952_medium.mp4": "pink-blue-fluid-wave.mp4",
    "169630-841557065_medium.mp4": "fire-ice-ring-particles.mp4",
    "20072-307163785_medium.mp4": "blue-ink-drop-white.mp4",
    "202587-918431513_medium.mp4": "emerald-dot-wave.mp4",
    "206846_medium.mp4": "purple-smoke-trails.mp4",
    "214404_medium.mp4": "crimson-ember-smoke.mp4",
    "219749_medium.mp4": "dark-amber-sparks.mp4",
    "220232_medium.mp4": "golden-ember-dust.mp4",
    "22908-331768732_medium.mp4": "deep-blue-ink-swirl.mp4",
    "25696-352026473_medium.mp4": "starfield-warp-streaks.mp4",
    "26097-357512275_medium.mp4": "gold-light-streaks-tunnel.mp4",
    "26475-360248610_medium.mp4": "cyan-red-neon-corridor.mp4",
    "27439-363642443_medium (1).mp4": "purple-gold-neon-corridor.mp4",
    "27803-365891137_medium (1).mp4": "blazing-fire-flames.mp4",
    "304019_medium.mp4": "calm-ocean-ripples.mp4",
    "33628-397860881_medium.mp4": "amber-blue-cyber-tunnel.mp4",
    "4382-178617337_medium.mp4": "soft-teal-gradient-glow.mp4",
    "4760-179739327_medium.mp4": "minimal-falling-lines.mp4",
    "48501-454713916_medium.mp4": "blue-sky-clouds.mp4",
    "5192-183786490_medium.mp4": "warm-hexagon-bokeh.mp4",
    "5200-183786525_medium.mp4": "teal-nebula-stars.mp4",
    "53005-472531762_medium.mp4": "green-bokeh-glow.mp4",
    "55859-504238916_medium.mp4": "multicolor-bokeh-bubbles.mp4",
    "6266-190550868_medium.mp4": "teal-purple-silk-wave.mp4",
    "63885-508273140_medium.mp4": "red-pink-neon-tunnel.mp4",
    "65492-514501816_medium.mp4": "red-blue-kaleidoscope.mp4",
    "65494-514501826_medium.mp4": "cyan-green-kaleidoscope.mp4",
    "80310-572838324_medium.mp4": "amber-particle-burst.mp4",
}


def resolve_background_file(kind: str, filename: str) -> Path | None:
    if kind not in ("videos", "photos"):
        return None
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return None
    folder = VIDEOS_DIR if kind == "videos" else PHOTOS_DIR
    exts = VIDEO_EXTS if kind == "videos" else PHOTO_EXTS
    target = (folder / filename).resolve()
    try:
        target.relative_to(folder.resolve())
    except ValueError:
        return None
    if not target.exists() or not target.is_file() or target.suffix.lower() not in exts:
        if kind == "videos" and filename in LEGACY_VIDEO_ALIASES:
            alias_target = (folder / LEGACY_VIDEO_ALIASES[filename]).resolve()
            try:
                alias_target.relative_to(folder.resolve())
            except ValueError:
                return None
            if alias_target.exists() and alias_target.is_file():
                return alias_target
        return None
    return target


def resolve_extra_background_file(folder_id: str, filename: str) -> Path | None:
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return None
    entry = next((f for f in _EXTRA_FOLDERS if f["id"] == folder_id), None)
    if not entry:
        return None
    folder = Path(entry["path"])
    if not folder.exists() or not folder.is_dir():
        return None
    allowed_kind = entry["kind"]
    exts = (
        VIDEO_EXTS
        if allowed_kind == "video"
        else (PHOTO_EXTS if allowed_kind == "photo" else VIDEO_EXTS | PHOTO_EXTS)
    )
    target = (folder / filename).resolve()
    try:
        target.relative_to(folder.resolve())
    except ValueError:
        return None
    if not target.exists() or not target.is_file() or target.suffix.lower() not in exts:
        return None
    return target
