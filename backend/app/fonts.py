from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from .config import USER_ASSETS_DIR

FONT_PACK_DIR = (
    USER_ASSETS_DIR / "resources" / "tamil-font-pack"
    if (USER_ASSETS_DIR / "resources" / "tamil-font-pack").exists()
    else USER_ASSETS_DIR / "Tamil Font pack"
)
_FONT_CACHE: list[dict[str, Any]] | None = None
_FONT_FILES: dict[str, Path] = {}


def _parse_ttf_info(path: Path) -> tuple[str, int]:
    data = path.read_bytes()
    if len(data) < 12:
        return ("", 0)
    num_tables = struct.unpack(">H", data[4:6])[0]
    tables: dict[str, tuple[int, int]] = {}
    for i in range(num_tables):
        entry_off = 12 + i * 16
        if entry_off + 16 > len(data):
            break
        tag = data[entry_off : entry_off + 4].decode("latin1", "ignore")
        offset, length = struct.unpack(">II", data[entry_off + 8 : entry_off + 16])
        tables[tag] = (offset, length)

    name_str = ""
    if "name" in tables:
        off, _ = tables["name"]
        if off + 6 <= len(data):
            _fmt, count, str_off = struct.unpack(">HHH", data[off : off + 6])
            for i in range(count):
                rec_off = off + 6 + i * 12
                if rec_off + 12 > len(data):
                    break
                pid, _eid, _lid, nid, nlen, noff = struct.unpack(
                    ">HHHHHH", data[rec_off : rec_off + 12]
                )
                if nid not in (1, 4):
                    continue
                start = off + str_off + noff
                raw = data[start : start + nlen]
                try:
                    decoded = (
                        raw.decode("utf-16-be") if pid in (0, 3) else raw.decode("latin1")
                    )
                except Exception:
                    continue
                cleaned = decoded.replace("\x00", "").strip()
                if nid == 4 and cleaned:
                    name_str = cleaned
                    break
                elif nid == 1 and not name_str and cleaned:
                    name_str = cleaned

    tamil_count = 0
    if "cmap" in tables:
        off, _ = tables["cmap"]
        if off + 4 <= len(data):
            _ver, nsub = struct.unpack(">HH", data[off : off + 4])
            seen_offs: set[int] = set()
            for i in range(nsub):
                rec_off = off + 4 + i * 8
                if rec_off + 8 > len(data):
                    return (name_str, tamil_count)
                _pid, _eid, soff = struct.unpack(">HHI", data[rec_off : rec_off + 8])
                if soff in seen_offs:
                    continue
                seen_offs.add(soff)
                s = off + soff
                if s + 8 > len(data):
                    continue
                sfmt = struct.unpack(">H", data[s : s + 2])[0]
                if sfmt == 4:
                    seg_count = struct.unpack(">H", data[s + 6 : s + 8])[0] // 2
                    ends_off = s + 14
                    starts_off = ends_off + 2 * seg_count + 2
                    if starts_off + 2 * seg_count > len(data):
                        continue
                    ends = struct.unpack(f">{seg_count}H", data[ends_off : ends_off + 2 * seg_count])
                    starts = struct.unpack(
                        f">{seg_count}H", data[starts_off : starts_off + 2 * seg_count]
                    )
                    for a, b in zip(starts, ends):
                        lo, hi = max(a, 0x0B80), min(b, 0x0BFF)
                        if lo <= hi:
                            tamil_count += hi - lo + 1
                elif sfmt == 12 and s + 16 <= len(data):
                    ngroups = struct.unpack(">I", data[s + 12 : s + 16])[0]
                    for g in range(ngroups):
                        goff = s + 16 + g * 12
                        if goff + 12 > len(data):
                            break
                        a, b, _ = struct.unpack(">III", data[goff : goff + 12])
                        lo, hi = max(a, 0x0B80), min(b, 0x0BFF)
                        if lo <= hi:
                            tamil_count += hi - lo + 1

    return (name_str, tamil_count)


def list_tamil_fonts(min_tamil_glyphs: int = 80) -> list[dict[str, Any]]:
    global _FONT_CACHE, _FONT_FILES
    if _FONT_CACHE is not None:
        return _FONT_CACHE

    items: list[dict[str, Any]] = []
    files_map: dict[str, Path] = {}
    seen_names: set[str] = set()

    if FONT_PACK_DIR.exists() and FONT_PACK_DIR.is_dir():
        candidates = sorted(
            (p for p in FONT_PACK_DIR.iterdir() if p.is_file() and p.suffix.lower() in (".ttf", ".otf")),
            key=lambda p: p.name.lower(),
        )
        for path in candidates:
            try:
                name, tamil_glyphs = _parse_ttf_info(path)
            except Exception:
                continue
            if tamil_glyphs < min_tamil_glyphs:
                continue
            display_name = name or path.stem
            norm_key = display_name.lower().strip()
            if norm_key in seen_names:
                continue
            seen_names.add(norm_key)
            fname = path.name
            files_map[fname] = path
            items.append(
                {
                    "id": f"pack:{fname}",
                    "name": display_name,
                    "filename": fname,
                    "url": f"/api/v1/fonts/{fname}",
                    "tamil_glyphs": tamil_glyphs,
                }
            )

    items.sort(key=lambda x: str(x["name"]).lower())
    _FONT_FILES = files_map
    _FONT_CACHE = items
    return items


def resolve_font_file(filename: str) -> Path | None:
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return None
    if _FONT_CACHE is None:
        list_tamil_fonts()
    path = _FONT_FILES.get(filename)
    if path is not None and path.exists():
        return path
    return None
