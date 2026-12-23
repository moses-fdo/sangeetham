from __future__ import annotations

import re
from typing import Any

from .normalization import clean_unicode

_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_SECTION_HEADER_RE = re.compile(r"^\[(?P<inner>[^\]]+)\]\s*$")
_REPEAT_RE = re.compile(r"\s*[xX](\d+)\s*$")
_META_RE = re.compile(
    r"^(?P<key>title|alt|language|license|keywords|arrangement|tempo|bpm|time|time_signature|key|musical_key)\s*:\s*(?P<val>.+)$",
    re.IGNORECASE,
)


def _infer_section_type(label: str, display_name: str = "") -> str:
    combined = f"{label} {display_name}".lower()
    if "pre" in combined or label.upper() in ("PC", "PRE"):
        return "pre_chorus"
    if "bridge" in combined or label.upper().startswith("B"):
        return "bridge"
    if "chorus" in combined or "pallavi" in combined or label.upper() in ("C", "CH"):
        return "chorus"
    if "intro" in combined:
        return "intro"
    if "outro" in combined or "end" in combined:
        return "outro"
    if "tag" in combined:
        return "tag"
    if (
        "verse" in combined
        or "charanam" in combined
        or label.upper().startswith("V")
        or label.upper() == "P"
    ):
        return "verse"
    return "custom"


def _parse_lyric_line(raw: str) -> dict[str, str | None]:
    parts = [clean_unicode(p) for p in raw.split("|")]
    parts = [p for p in parts if p]
    if not parts:
        return {"text_tamil": None, "text_tanglish": None, "text_english": None}

    if len(parts) == 1:
        text = parts[0]
        if _TAMIL_RE.search(text):
            return {"text_tamil": text, "text_tanglish": None, "text_english": None}
        return {"text_tamil": None, "text_tanglish": text, "text_english": None}

    first, second = parts[0], parts[1]
    third = parts[2] if len(parts) >= 3 else None
    if _TAMIL_RE.search(first):
        return {"text_tamil": first, "text_tanglish": second, "text_english": third}
    return {
        "text_tamil": second if _TAMIL_RE.search(second) else None,
        "text_tanglish": first,
        "text_english": third or (None if _TAMIL_RE.search(second) else second),
    }


def parse_sangeetham_song(raw_text: str, fallback_title: str = "Untitled Song") -> dict[str, Any]:
    lines = [ln.rstrip("\r") for ln in raw_text.splitlines()]
    meta: dict[str, Any] = {
        "title": "",
        "alternate_titles": [],
        "language": "ta",
        "license_status": "church_owned",
        "keywords": "",
        "default_arrangement": [],
        "tempo_bpm": None,
        "time_signature": None,
        "musical_key": None,
    }
    sections: list[dict[str, Any]] = []
    cur_sec: dict[str, Any] | None = None
    in_body = False

    has_headers = any(_SECTION_HEADER_RE.match(ln.strip()) for ln in lines)

    if not has_headers:
        body_lines: list[str] = []
        for ln in lines:
            stripped = ln.strip()
            m_meta = _META_RE.match(stripped) if not body_lines else None
            if m_meta:
                _apply_meta(meta, m_meta.group("key").lower(), m_meta.group("val").strip())
            else:
                body_lines.append(ln)

        blocks = [
            [l.strip() for l in block.splitlines() if l.strip()]
            for block in "\n".join(body_lines).split("\n\n")
        ]
        blocks = [b for b in blocks if b]
        for idx, blk in enumerate(blocks):
            label = "C" if idx == 0 else f"V{idx}"
            sections.append(
                {
                    "label": label,
                    "section_type": "chorus" if idx == 0 else "verse",
                    "lines": [_parse_lyric_line(l) for l in blk],
                }
            )
    else:
        used_labels: set[str] = set()
        for ln in lines:
            stripped = ln.strip()
            if not stripped:
                continue
            if not in_body:
                m_meta = _META_RE.match(stripped)
                if m_meta:
                    _apply_meta(meta, m_meta.group("key").lower(), m_meta.group("val").strip())
                    continue

            m_sec = _SECTION_HEADER_RE.match(stripped)
            if m_sec:
                in_body = True
                inner = m_sec.group("inner").strip()
                inner = _REPEAT_RE.sub("", inner).strip()
                parts = [p.strip() for p in inner.split("|")]
                raw_label = parts[0] or f"S{len(sections) + 1}"
                display_name = parts[1] if len(parts) >= 2 else ""

                label = raw_label.upper() if len(raw_label) <= 5 else raw_label[:5].upper()
                base = label
                counter = 2
                while label in used_labels:
                    label = f"{base}{counter}"
                    counter += 1
                used_labels.add(label)

                cur_sec = {
                    "label": label,
                    "section_type": _infer_section_type(raw_label, display_name),
                    "lines": [],
                }
                sections.append(cur_sec)
                continue

            if cur_sec is None:
                cur_sec = {"label": "C", "section_type": "chorus", "lines": []}
                used_labels.add("C")
                sections.append(cur_sec)
            in_body = True
            cur_sec["lines"].append(_parse_lyric_line(stripped))

    sections = [s for s in sections if s["lines"]]
    if not meta["title"]:
        if sections and sections[0]["lines"]:
            first = sections[0]["lines"][0]
            meta["title"] = (
                first["text_tamil"]
                or first["text_tanglish"]
                or first["text_english"]
                or fallback_title
            )
        else:
            meta["title"] = fallback_title
    if not meta["default_arrangement"]:
        meta["default_arrangement"] = [s["label"] for s in sections]

    return {**meta, "sections": sections}


def _apply_meta(meta: dict[str, Any], key: str, val: str) -> None:
    if key == "title":
        meta["title"] = clean_unicode(val)
    elif key == "alt":
        meta["alternate_titles"] = [clean_unicode(x) for x in val.split(",") if x.strip()]
    elif key == "language":
        meta["language"] = val.lower()
    elif key == "license":
        allowed = {"public_domain", "licensed", "church_owned", "unverified"}
        meta["license_status"] = val.lower() if val.lower() in allowed else "unverified"
    elif key == "keywords":
        meta["keywords"] = clean_unicode(val)
    elif key == "arrangement":
        meta["default_arrangement"] = [
            tok.strip().upper() for tok in val.replace(",", " ").split() if tok.strip()
        ]
    elif key in ("tempo", "bpm"):
        m_num = re.search(r"\d+", val)
        if m_num:
            meta["tempo_bpm"] = int(m_num.group(0))
    elif key in ("time", "time_signature"):
        meta["time_signature"] = clean_unicode(val)
    elif key in ("key", "musical_key"):
        meta["musical_key"] = clean_unicode(val)


def export_sangeetham_song(song: dict[str, Any]) -> str:
    out = [f"title: {song['title']}"]
    if song.get("alternate_titles"):
        out.append(f"alt: {', '.join(song['alternate_titles'])}")
    out.append(f"language: {song.get('language', 'ta')}")
    out.append(f"license: {song.get('license_status', 'unverified')}")
    if song.get("default_arrangement"):
        out.append(f"arrangement: {' '.join(song['default_arrangement'])}")
    if song.get("tempo_bpm"):
        out.append(f"tempo: {song['tempo_bpm']}")
    if song.get("time_signature"):
        out.append(f"time_signature: {song['time_signature']}")
    if song.get("musical_key"):
        out.append(f"key: {song['musical_key']}")
    out.append("")

    for sec in song.get("sections", []):
        stype = sec.get("section_type", "verse").replace("_", "-").title()
        out.append(f"[{sec['label']} | {stype}]")
        for ln in sec.get("lines", []):
            ta = ln.get("text_tamil") or ""
            tg = ln.get("text_tanglish") or ""
            en = ln.get("text_english") or ""
            if ta and tg:
                out.append(f"{ta} | {tg}")
            elif ta:
                out.append(ta)
            elif tg:
                out.append(tg)
            elif en:
                out.append(en)
        out.append("")

    return "\n".join(out).rstrip() + "\n"
