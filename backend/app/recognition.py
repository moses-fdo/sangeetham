from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from .normalization import (
    consonant_similarity,
    containment_similarity,
    ngram_similarity,
    normalize_key,
    syllable_similarity,
    token_prefix_similarity,
    weighted_edit_similarity,
)
from .reference_parser import parse_bible_reference
from .state import SessionManager


@dataclass
class CandidateLine:
    song_id: str
    section_id: str
    section_label: str
    section_type: str
    line_index: int
    text: str
    normalized_key: str
    prior: float = 0.0
    reason: str = "next_line"


@dataclass
class ScoredCandidate:
    candidate: CandidateLine
    score: float


@dataclass
class TranscriptResult:
    text: str
    confidence: float
    backend: str


class RecognitionBackend(ABC):
    """Pluggable ASR / acoustic backend interface for older-laptop flexibility."""

    name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        return None

    @abstractmethod
    def transcribe_window(
        self, pcm_16k: bytes, language_hint: str = "ta"
    ) -> TranscriptResult:
        return None

    def fast_score_candidates(
        self, text: str, candidates: list[CandidateLine]
    ) -> list[ScoredCandidate]:
        norm_in = normalize_key(text)
        words = norm_in.split()
        tail_long = " ".join(words[-10:]) if len(words) > 10 else norm_in
        tail_short = " ".join(words[-5:]) if len(words) > 5 else norm_in
        scored: list[ScoredCandidate] = []
        for cand in candidates:
            jaccard = ngram_similarity(tail_long, cand.normalized_key, n=3)
            contain_long = containment_similarity(tail_long, cand.normalized_key, n=3)
            contain_short = containment_similarity(tail_short, cand.normalized_key, n=3)
            prefix_long = token_prefix_similarity(
                tail_long, cand.normalized_key, prefix_len=4
            )
            prefix_short = token_prefix_similarity(
                tail_short, cand.normalized_key, prefix_len=4
            )
            score_long = max(
                jaccard,
                contain_long * 0.86,
                (contain_long * 0.6 + prefix_long * 0.4) * 0.92,
            )
            score_short = max(
                contain_short * 0.82,
                (contain_short * 0.55 + prefix_short * 0.45) * 0.86,
            )
            total = min(1.0, max(score_long, score_short) + cand.prior)
            scored.append(ScoredCandidate(candidate=cand, score=round(total, 4)))
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored

    def score_candidates(
        self, text: str, candidates: list[CandidateLine]
    ) -> list[ScoredCandidate]:
        norm_in = normalize_key(text)
        words = norm_in.split()
        tail_long = " ".join(words[-10:]) if len(words) > 10 else norm_in
        tail_short = " ".join(words[-5:]) if len(words) > 5 else norm_in
        scored: list[ScoredCandidate] = []
        for cand in candidates:
            jaccard = ngram_similarity(tail_long, cand.normalized_key, n=3)
            contain_long = containment_similarity(tail_long, cand.normalized_key, n=3)
            contain_short = containment_similarity(tail_short, cand.normalized_key, n=3)
            prefix_long = token_prefix_similarity(
                tail_long, cand.normalized_key, prefix_len=4
            )
            prefix_short = token_prefix_similarity(
                tail_short, cand.normalized_key, prefix_len=4
            )
            base_long = max(
                jaccard,
                contain_long * 0.86,
                (contain_long * 0.6 + prefix_long * 0.4) * 0.92,
            )

            if jaccard >= 0.92 or contain_long >= 0.95:
                score_long = base_long
                score_short = max(
                    contain_short * 0.82,
                    (contain_short * 0.55 + prefix_short * 0.45) * 0.86,
                )
            else:
                text_key = normalize_key(cand.text) if cand.text else cand.normalized_key
                w_edit_long = weighted_edit_similarity(tail_long, text_key)
                w_edit_short = weighted_edit_similarity(tail_short, text_key)
                if cand.normalized_key and cand.normalized_key != text_key:
                    w_edit_long = max(
                        w_edit_long,
                        weighted_edit_similarity(tail_long, cand.normalized_key),
                    )
                    w_edit_short = max(
                        w_edit_short,
                        weighted_edit_similarity(tail_short, cand.normalized_key),
                    )
                syl_sim = syllable_similarity(text, cand.text) if cand.text else 0.0
                cons_sim = consonant_similarity(tail_long, text_key)

                syl_blend = (syl_sim * 0.45 + jaccard * 0.55) * 0.88
                w_edit_score = (
                    w_edit_long * 0.94 if w_edit_long >= 0.65 else w_edit_long * 0.72
                )
                w_edit_short_score = (
                    w_edit_short * 0.82 if w_edit_short >= 0.65 else w_edit_short * 0.68
                )
                cons_score = (
                    cons_sim * 0.78 if cons_sim >= 0.7 else cons_sim * 0.62
                )
                score_long = max(base_long, w_edit_score, syl_blend, cons_score)
                score_short = max(
                    contain_short * 0.82,
                    (contain_short * 0.55 + prefix_short * 0.45) * 0.86,
                    w_edit_short_score,
                )

            sim = max(score_long, score_short)
            total = min(1.0, sim + cand.prior)
            scored.append(ScoredCandidate(candidate=cand, score=round(total, 4)))
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored


class MockRecognitionBackend(RecognitionBackend):
    """Offline zero-dependency backend used for Phase 1/PoC simulation and tests."""

    name = "mock_phase1"

    def is_available(self) -> bool:
        return True

    def transcribe_window(
        self, pcm_16k: bytes, language_hint: str = "ta"
    ) -> TranscriptResult:
        return TranscriptResult(text="", confidence=0.0, backend=self.name)


class ConstrainedSongAligner:
    """
    Playlist-scoped and section-aware aligner with confidence gating,
    runner-up margin checks, and hold-when-unsure safety.
    """

    def __init__(
        self,
        backend: RecognitionBackend,
        line_threshold: float = 0.42,
        section_threshold: float = 0.48,
        min_margin: float = 0.08,
        cooldown_ms: int = 600,
    ) -> None:
        self.backend = backend
        self.line_threshold = line_threshold
        self.section_threshold = section_threshold
        self.min_margin = min_margin
        self.cooldown_ms = cooldown_ms
        self._last_advance_ms = 0.0
        self._last_song_lock_ms = 0.0
        self._last_song_lock_id: str | None = None
        self._last_chorus_by_song: dict[str, str] = {}
        self._pending_switch_target: tuple[str, str, str] | None = None
        self._pending_switch_count = 0
        self._pending_vote: tuple[str, str, int] | None = None
        self._pending_vote_count = 0
        self._repeat_streak = 0
        self._last_matched_pos: tuple[str, int] | None = None
        # Rolling multi-chunk buffer for Song Mode (combines split Sarvam phrases)
        self._song_chunks: list[tuple[float, str]] = []
        self.last_combined_phrase: str = ""
        self._worship_fillers: set[str] = {
            normalize_key(w)
            for w in (
                "hallelujah", "haleluya", "alleluya", "amen", "stothiram",
                "yesuve", "yesu", "appa", "oh", "o", "lord", "jesus", "father",
                "அல்லேலூயா", "ஆமென்", "ஸ்தோத்திரம்", "இயேசுவே", "இயேசு", "அப்பா", "ஓ",
            )
            if normalize_key(w)
        }

    def _update_song_buffer(self, text: str, now_ms: float) -> str:
        """Maintain a rolling 3-chunk / 10s / 14-word phrase buffer with overlap dedup."""
        if self._song_chunks and (now_ms - self._song_chunks[-1][0]) > 6000.0:
            self._song_chunks.clear()
        self._song_chunks = [
            (ts, t) for ts, t in self._song_chunks if (now_ms - ts) <= 10000.0
        ]
        cleaned = text.strip()
        if cleaned:
            self._song_chunks.append((now_ms, cleaned))
        if len(self._song_chunks) > 3:
            self._song_chunks = self._song_chunks[-3:]

        merged_words: list[str] = []
        merged_norm: list[str] = []
        for _ts, chunk in self._song_chunks:
            cw = [w for w in chunk.split() if w.strip()]
            cn = [normalize_key(w) for w in cw]
            # Deduplicate overlapping boundary words (up to 4 words)
            overlap = 0
            max_ov = min(4, len(merged_norm), len(cn))
            for k in range(max_ov, 0, -1):
                if merged_norm[-k:] == cn[:k]:
                    overlap = k
                    break
            merged_words.extend(cw[overlap:])
            merged_norm.extend(cn[overlap:])
        if len(merged_words) > 14:
            merged_words = merged_words[-14:]
        combined = " ".join(merged_words).strip()
        self.last_combined_phrase = combined
        return combined

    def _clear_song_buffer(self) -> None:
        self._song_chunks.clear()
        self.last_combined_phrase = ""
        self._repeat_streak = 0
        self._pending_vote: tuple[str, str, int] | None = None
        self._pending_vote_count = 0

    def build_candidates(self, session: SessionManager) -> list[CandidateLine]:
        song = session.get_active_song_snapshot()
        if not song:
            return []

        sections = song["sections"]
        sec_idx = next(
            (i for i, s in enumerate(sections) if s["id"] == song["section_id"]),
            0,
        )
        cur_sec = sections[sec_idx]
        cur_line = song["line_index"]
        arrangement = song.get("default_arrangement") or []
        candidates: list[CandidateLine] = []

        def _add_line(
            sec: dict[str, Any], l_idx: int, prior: float, reason: str
        ) -> None:
            if not (0 <= l_idx < len(sec["lines"])):
                return
            ln = sec["lines"][l_idx]
            combined = " ".join(
                filter(
                    None,
                    [ln.get("text_tamil"), ln.get("text_tanglish"), ln.get("text_english")],
                )
            )
            candidates.append(
                CandidateLine(
                    song_id=song["id"],
                    section_id=sec["id"],
                    section_label=sec["label"],
                    section_type=sec["section_type"],
                    line_index=l_idx,
                    text=(
                        ln.get("text_tamil")
                        or ln.get("text_tanglish")
                        or ln.get("text_english")
                        or ""
                    ),
                    normalized_key=normalize_key(combined),
                    prior=prior,
                    reason=reason,
                )
            )

        # Prioritize ALL lines across ALL sections of the active song so
        # singing Verse 1 -> Verse 2 -> Chorus (any line) stays on this song
        # instead of falling through to a different song in the database.
        seen_keys: set[tuple[str, int]] = set()

        def _add_unique(sec: dict[str, Any], l_idx: int, prior: float, reason: str) -> None:
            key = (sec["id"], l_idx)
            if key in seen_keys:
                return
            seen_keys.add(key)
            _add_line(sec, l_idx, prior=prior, reason=reason)

        _add_unique(cur_sec, cur_line, prior=0.04, reason="repeat_current")
        _add_unique(cur_sec, cur_line + 1, prior=0.08, reason="next_line")
        _add_unique(cur_sec, cur_line + 2, prior=0.04, reason="skip_line")
        _add_unique(cur_sec, cur_line + 3, prior=0.03, reason="skip_line")
        if cur_line != 0:
            _add_unique(cur_sec, 0, prior=0.04, reason="repeat_section")
        for l_idx in range(len(cur_sec["lines"])):
            _add_unique(cur_sec, l_idx, prior=0.025, reason="same_section_line")

        at_end = cur_line >= max(0, len(cur_sec["lines"]) - 2)
        next_label = None
        if cur_sec["label"] in arrangement:
            pos = arrangement.index(cur_sec["label"])
            if pos + 1 < len(arrangement):
                next_label = arrangement[pos + 1]

        # Remember the most recently sung chorus for this song (V1 -> C -> V2 -> C)
        if str(cur_sec.get("section_type", "")).lower() == "chorus":
            self._last_chorus_by_song[song["id"]] = cur_sec["id"]
        last_chorus_id = self._last_chorus_by_song.get(song["id"])

        for idx, sec in enumerate(sections):
            if sec["id"] == cur_sec["id"]:
                continue
            is_next = bool((next_label and sec["label"] == next_label) or idx == sec_idx + 1)
            is_recent_chorus = bool(
                last_chorus_id and sec["id"] == last_chorus_id and at_end
            )
            if is_recent_chorus:
                base_prior = 0.08
                line_prior = 0.045
                reason = "repeat_chorus"
            elif is_next:
                base_prior = 0.07 if at_end else 0.04
                line_prior = 0.035
                reason = "next_section"
            else:
                base_prior = 0.035
                line_prior = 0.02
                reason = "jump_section"
            _add_unique(sec, 0, prior=base_prior, reason=reason)
            for l_idx in range(1, len(sec["lines"])):
                _add_unique(sec, l_idx, prior=line_prior, reason=reason)

        # Cross-line pair candidates: catch singing that flows across line[i] -> line[i+1]
        for sec in sections:
            sec_lines = sec.get("lines") or []
            for l_idx in range(len(sec_lines) - 1):
                a = sec_lines[l_idx]
                b = sec_lines[l_idx + 1]
                a_txt = a.get("text_tamil") or a.get("text_tanglish") or a.get("text_english") or ""
                b_txt = b.get("text_tamil") or b.get("text_tanglish") or b.get("text_english") or ""
                joined = f"{a_txt} {b_txt}".strip()
                norm_j = normalize_key(joined)
                if not norm_j:
                    continue
                is_cur_pair = sec["id"] == cur_sec["id"] and l_idx == cur_line
                pair_prior = 0.045 if is_cur_pair else 0.02
                candidates.append(
                    CandidateLine(
                        song_id=song["id"],
                        section_id=sec["id"],
                        section_label=sec["label"],
                        section_type=sec["section_type"],
                        line_index=l_idx,
                        text=joined,
                        normalized_key=norm_j,
                        prior=pair_prior,
                        reason="cross_line_pair",
                    )
                )

        return candidates

    def process_transcript(
        self,
        session: SessionManager,
        text: str,
        force: bool = False,
        alternatives: list[str] | None = None,
    ) -> dict[str, Any]:
        now_ms = time.monotonic() * 1000.0
        text = text.strip()
        phrases = [text] + [
            a.strip() for a in (alternatives or []) if a and a.strip() and a.strip() != text
        ]
        phrases = [p for p in phrases if p]
        if not phrases:
            return {"action": "ignored", "reason": "empty_text"}

        voice_cmd = self._detect_voice_command(phrases)
        if voice_cmd:
            # Strict mode isolation:
            # - Song mode ignores Bible chapter/verse voice commands
            # - Bible mode ignores generic slide commands (only Bible navigation)
            if session.mode == "song" and voice_cmd in ("next_chapter", "prev_chapter", "next_verse", "prev_verse"):
                voice_cmd = None
            elif session.mode == "bible" and voice_cmd in ("next_slide", "prev_slide"):
                voice_cmd = None
        if voice_cmd:
            return self._execute_voice_command(session, voice_cmd, now_ms)

        if session.mode in ("bible", "standby"):
            ref = None
            for p in phrases:
                ref = parse_bible_reference(p)
                if ref:
                    break
            tr_code: str | None = None
            book_number = 0
            chapter = 0
            verse_num = 1
            conf = 0.0
            match_kind = "reference"

            if ref:
                book_number = ref.book_number
                chapter = ref.chapter
                verse_num = ref.verse or 1
                conf = ref.confidence
                tr_code = self._resolve_translation(session, book_number, chapter, verse_num)
                if not tr_code:
                    return {
                        "action": "hold",
                        "reason": "verse_not_in_db",
                        "parsed": {
                            "book_number": book_number,
                            "chapter": chapter,
                            "verse": verse_num,
                            "confidence": conf,
                        },
                    }
            else:
                quote_hit = None
                for p in phrases:
                    hit = self._search_bible_quote(session, p)
                    if hit and (quote_hit is None or hit[4] > quote_hit[4]):
                        quote_hit = hit
                if not quote_hit:
                    return {"action": "hold", "reason": "no_reference_detected"}
                tr_code, book_number, chapter, verse_num, conf = quote_hit
                match_kind = "quote"

            session.confidence = conf

            if session.mode == "standby":
                status = "confirmed" if conf >= 0.75 else "pending"
                entry = session.log_standby_verse(
                    tr_code, book_number, chapter, verse_num, status=status
                )
                session._bump()
                return {
                    "action": "standby_logged",
                    "reason": match_kind,
                    "status": status,
                    "confidence": conf,
                    "entry": entry,
                }

            if session.control_level == "manual" and not force:
                return {
                    "action": "hold",
                    "reason": "manual_mode",
                    "confidence": conf,
                }

            ok = session._jump_to_verse(tr_code, book_number, chapter, verse_num)
            if ok:
                session.display_state = "active"
                session._bump()
                return {
                    "action": "jumped_verse",
                    "reason": match_kind,
                    "confidence": conf,
                    "translation": tr_code,
                }
            return {"action": "hold", "reason": "verse_not_found"}

        if session.control_level == "manual" and not force:
            return {"action": "hold", "reason": "manual_mode"}

        if not force and now_ms - self._last_advance_ms < self.cooldown_ms:
            return {"action": "hold", "reason": "cooldown"}

        candidates = self.build_candidates(session)
        if not candidates:
            return {"action": "hold", "reason": "no_candidates"}

        # Song Mode rolling buffer: combine recent chunks with overlap dedup so
        # split words ("தேவனே" + "நான் உமதண்டையில்") match the right song strongly.
        combined_phrase = self._update_song_buffer(text, now_ms)
        search_phrases = list(phrases)
        if combined_phrase and combined_phrase not in search_phrases:
            search_phrases.insert(0, combined_phrase)

        all_probable = self._rank_probable_songs(session, search_phrases, limit=10)
        probable = all_probable[:5]
        session.probable_songs = probable

        # For active-song slide advancement, score the latest chunk first (fast!),
        # and only include the combined phrase when the latest chunk is short (<= 2 words).
        slide_phrases = list(phrases)
        if combined_phrase and len(normalize_key(text).split()) <= 2 and combined_phrase not in slide_phrases:
            slide_phrases.append(combined_phrase)

        best_phrase = slide_phrases[0]
        scored = self.backend.score_candidates(best_phrase, candidates)
        for p in slide_phrases[1:]:
            alt_scored = self.backend.score_candidates(p, candidates)
            if alt_scored and scored and alt_scored[0].score > scored[0].score:
                scored = alt_scored
                best_phrase = p

        top = scored[0]
        runner_up_score = scored[1].score if len(scored) > 1 else 0.0
        margin = top.score - runner_up_score
        is_section_jump = top.candidate.section_id != session.active_section_id
        threshold = self.section_threshold if is_section_jump else self.line_threshold

        if top.score < 0.78:
            # Strip generic worship fillers when judging catalog-switch strength
            def _non_filler_words(p: str) -> list[str]:
                return [w for w in normalize_key(p).split() if w and w not in self._worship_fillers]

            best_norm_len = max(
                (len("".join(_non_filler_words(p))) for p in search_phrases),
                default=0,
            )
            best_word_count = max(
                (len(_non_filler_words(p)) for p in search_phrases),
                default=0,
            )
            playlist_hit_item = next(
                (
                    m
                    for m in all_probable
                    if not m.get("is_active") and m.get("is_playlist")
                ),
                None,
            )
            catalog_hit = next(
                (m for m in all_probable if not m.get("is_active")),
                None,
            )
            pl_score = playlist_hit_item["confidence"] if playlist_hit_item else 0.0
            cat_score = catalog_hit["confidence"] if catalog_hit else 0.0

            # Active-song stickiness: if the current song was just matched/sung
            # (within the last 25 seconds), demand much stronger evidence before
            # switching away to a different song in the catalog.
            in_active_lock = bool(
                session.active_song_id
                and session.active_song_id == self._last_song_lock_id
                and (now_ms - self._last_song_lock_ms) < 25000.0
            )
            active_matches = top.score >= threshold - 0.02

            if in_active_lock:
                min_cat_score = 0.90
                min_pl_score = 0.86
                min_lead = 0.28
            elif active_matches:
                # Current song is already matching — strongly prefer staying on it
                min_cat_score = 0.90
                min_pl_score = 0.86
                min_lead = 0.26
            else:
                min_cat_score = 0.78
                min_pl_score = max(self.section_threshold, 0.56)
                min_lead = 0.22

            # Manual Lock: never auto-switch away from the active song while locked
            if getattr(session, "auto_switch_locked", False) and not force:
                use_catalog = False
                use_playlist = False
            else:
                use_catalog = (
                    catalog_hit is not None
                    and best_norm_len >= 12
                    and (best_word_count >= 3 or cat_score >= 0.90)
                    and cat_score >= min_cat_score
                    and cat_score - top.score >= min_lead
                    and (catalog_hit.get("is_playlist") or cat_score > pl_score + 0.05)
                )
                use_playlist = (
                    not use_catalog
                    and playlist_hit_item is not None
                    and pl_score >= min_pl_score
                    and pl_score - top.score >= min_lead
                )

            # Confirm immediately for strong off-song matches (>= 0.84) so
            # switching feels snappy; only require 2 chunks for borderline ones.
            if (use_catalog or use_playlist) and not force:
                cand_hit = catalog_hit if use_catalog else playlist_hit_item
                cand_conf = cat_score if use_catalog else pl_score
                if cand_hit is not None and cand_conf < 0.84:
                    sw_key = ("song", str(cand_hit["song_id"]), str(cand_hit.get("section_id") or ""))
                    if self._pending_switch_target == sw_key:
                        self._pending_switch_count += 1
                    else:
                        self._pending_switch_target = sw_key
                        self._pending_switch_count = 1
                    if self._pending_switch_count < 2:
                        session._bump()
                        return {
                            "action": "hold",
                            "reason": "confirming_song_switch",
                            "confidence": cand_conf,
                            "target_song": cand_hit["song_id"],
                        }
                    self._pending_switch_target = None
                    self._pending_switch_count = 0
            elif not (use_catalog or use_playlist):
                # Reset pending off-song vote on an intervening non-matching chunk
                self._pending_switch_target = None
                self._pending_switch_count = 0

            if use_catalog and catalog_hit is not None:
                session.confidence = cat_score
                switch_reason = (
                    "playlist_match"
                    if catalog_hit.get("is_playlist")
                    else "catalog_match"
                )
                if session.control_level == "semi_auto" and not force:
                    session.proposal = {
                        "kind": "song",
                        "target_id": catalog_hit["song_id"],
                        "label": f"{catalog_hit['title']} · {catalog_hit['section_label']}",
                        "preview": catalog_hit["preview"],
                        "confidence": cat_score,
                    }
                    session._bump()
                    return {
                        "action": "proposed_song",
                        "reason": switch_reason,
                        "confidence": cat_score,
                        "target_song": catalog_hit["song_id"],
                        "target_section": catalog_hit["section_label"],
                        "target_line": catalog_hit["line_index"],
                    }
                session._set_song_position(
                    catalog_hit["song_id"],
                    section_id=catalog_hit["section_id"],
                    line_index=catalog_hit["line_index"],
                )
                session.repeat_line_only = False
                session.display_state = "active"
                self._last_advance_ms = now_ms
                self._last_song_lock_ms = now_ms
                self._last_song_lock_id = catalog_hit["song_id"]
                self._pending_vote = None
                self._pending_vote_count = 0
                self._clear_song_buffer()
                session._bump()
                return {
                    "action": "switched_song",
                    "reason": switch_reason,
                    "confidence": cat_score,
                    "target_song": catalog_hit["song_id"],
                    "target_section": catalog_hit["section_label"],
                    "target_line": catalog_hit["line_index"],
                }

            if use_playlist and playlist_hit_item is not None:
                session.confidence = pl_score
                if session.control_level == "semi_auto" and not force:
                    session.proposal = {
                        "kind": "song",
                        "target_id": playlist_hit_item["song_id"],
                        "label": f"{playlist_hit_item['title']} · {playlist_hit_item['section_label']}",
                        "preview": playlist_hit_item["preview"],
                        "confidence": pl_score,
                    }
                    session._bump()
                    return {
                        "action": "proposed_song",
                        "confidence": pl_score,
                        "target_song": playlist_hit_item["song_id"],
                        "target_section": playlist_hit_item["section_label"],
                        "target_line": playlist_hit_item["line_index"],
                    }
                session._set_song_position(
                    playlist_hit_item["song_id"],
                    section_id=playlist_hit_item["section_id"],
                    line_index=playlist_hit_item["line_index"],
                )
                session.repeat_line_only = False
                session.display_state = "active"
                self._last_advance_ms = now_ms
                self._last_song_lock_ms = now_ms
                self._last_song_lock_id = playlist_hit_item["song_id"]
                self._pending_vote = None
                self._pending_vote_count = 0
                self._clear_song_buffer()
                session._bump()
                return {
                    "action": "switched_song",
                    "reason": "playlist_match",
                    "confidence": pl_score,
                    "target_song": playlist_hit_item["song_id"],
                    "target_section": playlist_hit_item["section_label"],
                    "target_line": playlist_hit_item["line_index"],
                }

        session.confidence = top.score
        if top.score < threshold or (
            len(scored) > 1 and margin < self.min_margin and top.score < 0.78
        ):
            session._bump()
            return {
                "action": "hold",
                "reason": "low_confidence",
                "confidence": top.score,
                "margin": round(margin, 4),
                "probable_songs": probable,
            }

        if session.control_level == "semi_auto" and not force:
            session.proposal = {
                "kind": "section",
                "target_id": top.candidate.section_id,
                "label": f"{top.candidate.section_label} · L{top.candidate.line_index + 1}",
                "preview": top.candidate.text,
                "confidence": top.score,
            }
            session._bump()
            return {
                "action": "proposed",
                "reason": top.candidate.reason,
                "confidence": top.score,
                "target_section": top.candidate.section_label,
                "target_line": top.candidate.line_index,
            }

        if session.control_level == "auto" and not force:
            target_key = (
                top.candidate.song_id,
                top.candidate.section_id,
                top.candidate.line_index,
            )
            is_different = (
                top.candidate.section_id != session.active_section_id
                or top.candidate.line_index != session.active_line_index
            )
            if is_different and top.score < 0.72:
                if self._pending_vote == target_key:
                    self._pending_vote_count += 1
                else:
                    self._pending_vote = target_key
                    self._pending_vote_count = 1
                if self._pending_vote_count < 2:
                    session._bump()
                    return {
                        "action": "confirming",
                        "reason": "anti_flicker_vote",
                        "confidence": top.score,
                        "target_section": top.candidate.section_label,
                        "target_line": top.candidate.line_index,
                    }
            self._pending_vote = None
            self._pending_vote_count = 0

        changed = (
            top.candidate.section_id != session.active_section_id
            or top.candidate.line_index != session.active_line_index
        )
        matched_pos = (top.candidate.section_id, top.candidate.line_index)
        if matched_pos == self._last_matched_pos:
            self._repeat_streak += 1
        else:
            self._last_matched_pos = matched_pos
            self._repeat_streak = 1

        session._set_song_position(
            top.candidate.song_id,
            section_id=top.candidate.section_id,
            line_index=top.candidate.line_index,
        )
        if self._repeat_streak >= 2:
            session.repeat_line_only = True
            changed = True
        else:
            session.repeat_line_only = False

        session.display_state = "active"
        if changed:
            self._last_advance_ms = now_ms
            session._bump()

        return {
            "action": (
                "repeat_focus"
                if session.repeat_line_only
                else ("advanced" if changed else "confirmed")
            ),
            "reason": top.candidate.reason,
            "confidence": top.score,
            "margin": round(margin, 4),
            "target_section": top.candidate.section_label,
            "target_line": top.candidate.line_index,
            "repeat_line_only": session.repeat_line_only,
        }

    def _rank_probable_songs(
        self,
        session: SessionManager,
        phrases: list[str],
        limit: int = 5,
        min_confidence: float = 0.16,
    ) -> list[dict[str, Any]]:
        rows = session.conn.execute(
            """
            SELECT s.id AS song_id, s.title, s.tempo_bpm, s.time_signature, s.musical_key
            FROM service_playlist_items p
            JOIN songs s ON s.id = p.song_id
            WHERE p.service_id = ?
            ORDER BY p.sort_order ASC
            """,
            (session.service_id,),
        ).fetchall()
        playlist_ids = {r["song_id"] for r in rows}
        per_song: list[dict[str, Any]] = []

        for r in rows:
            cands: list[CandidateLine] = []
            for sec in session._get_song_sections(r["song_id"]):
                for ln in sec["lines"]:
                    combined = " ".join(
                        filter(
                            None,
                            [
                                ln.get("text_tamil"),
                                ln.get("text_tanglish"),
                                ln.get("text_english"),
                            ],
                        )
                    )
                    cands.append(
                        CandidateLine(
                            song_id=r["song_id"],
                            section_id=sec["id"],
                            section_label=sec["label"],
                            section_type=sec["section_type"],
                            line_index=ln["index"],
                            text=(
                                ln.get("text_tamil")
                                or ln.get("text_tanglish")
                                or ln.get("text_english")
                                or ""
                            ),
                            normalized_key=normalize_key(combined),
                            prior=0.0,
                            reason="probable_match",
                        )
                    )
            if not cands:
                continue
            best_hit = None
            for p in phrases:
                fast_scored = self.backend.fast_score_candidates(p, cands)[:2]
                top_cands = [sc.candidate for sc in fast_scored]
                scored = self.backend.score_candidates(p, top_cands)
                if scored and (best_hit is None or scored[0].score > best_hit.score):
                    best_hit = scored[0]
            if best_hit and best_hit.score >= min_confidence:
                per_song.append(
                    {
                        "song_id": r["song_id"],
                        "title": r["title"],
                        "section_id": best_hit.candidate.section_id,
                        "section_label": best_hit.candidate.section_label,
                        "line_index": best_hit.candidate.line_index,
                        "preview": best_hit.candidate.text,
                        "confidence": round(best_hit.score, 4),
                        "is_active": r["song_id"] == session.active_song_id,
                        "is_playlist": True,
                        "tempo_bpm": r["tempo_bpm"],
                        "time_signature": r["time_signature"],
                        "musical_key": r["musical_key"],
                    }
                )

        seen_ids = {item["song_id"] for item in per_song}
        matched_line_ids_to_phrase: dict[str, str] = {}
        for p in phrases:
            norm_p = normalize_key(p)
            toks = sorted(
                {t for t in norm_p.split() if len(t) >= 4},
                key=len,
                reverse=True,
            )[:3]
            if not toks:
                continue
            ws = norm_p.split()
            merged = [
                ws[i] + ws[i + 1]
                for i in range(len(ws) - 1)
                if len(ws[i]) >= 2
                and len(ws[i + 1]) >= 2
                and len(ws[i] + ws[i + 1]) >= 6
            ]
            fts_rows: list[Any] = []
            try:
                if len(toks) >= 2:
                    and_expr = " AND ".join(f'"{t}"' for t in toks[:2])
                    fts_rows = session.conn.execute(
                        """
                        SELECT line_id, song_id
                        FROM song_lines_fts
                        WHERE song_lines_fts MATCH ?
                        ORDER BY bm25(song_lines_fts)
                        LIMIT 40
                        """,
                        (and_expr,),
                    ).fetchall()
                if len(fts_rows) < 8:
                    or_terms = list(dict.fromkeys(toks + merged[:2]))
                    or_expr = " OR ".join(f'"{t}"' for t in or_terms)
                    or_hits = session.conn.execute(
                        """
                        SELECT line_id, song_id
                        FROM song_lines_fts
                        WHERE song_lines_fts MATCH ?
                        ORDER BY bm25(song_lines_fts)
                        LIMIT 40
                        """,
                        (or_expr,),
                    ).fetchall()
                    existing_lids = {fr["line_id"] for fr in fts_rows}
                    for oh in or_hits:
                        if oh["line_id"] not in existing_lids:
                            fts_rows.append(oh)
                            existing_lids.add(oh["line_id"])
            except Exception:
                fts_rows = []
            for fr in fts_rows:
                if fr["song_id"] in seen_ids:
                    continue
                lid = fr["line_id"]
                if lid not in matched_line_ids_to_phrase:
                    matched_line_ids_to_phrase[lid] = p

        if matched_line_ids_to_phrase:
            lids = list(matched_line_ids_to_phrase.keys())[:60]
            placeholders = ",".join("?" for _ in lids)
            line_rows = session.conn.execute(
                f"""
                SELECT l.id AS line_id, l.section_id, l.line_order,
                       l.text_tamil, l.text_tanglish, l.text_english, l.normalized_key,
                       sec.song_id, sec.label AS section_label, sec.section_type,
                       s.title, s.tempo_bpm, s.time_signature, s.musical_key
                FROM song_lines l
                JOIN song_sections sec ON sec.id = l.section_id
                JOIN songs s ON s.id = sec.song_id
                WHERE l.id IN ({placeholders})
                """,
                lids,
            ).fetchall()

            meta_by_song: dict[str, Any] = {}
            best_fast_by_song: dict[str, tuple[float, CandidateLine, str]] = {}
            for lr in line_rows:
                sid = lr["song_id"]
                if sid in seen_ids:
                    continue
                meta_by_song[sid] = lr
                phrase_for_line = matched_line_ids_to_phrase[lr["line_id"]]
                cand = CandidateLine(
                    song_id=sid,
                    section_id=lr["section_id"],
                    section_label=lr["section_label"],
                    section_type=lr["section_type"],
                    line_index=lr["line_order"],
                    text=(
                        lr["text_tamil"]
                        or lr["text_tanglish"]
                        or lr["text_english"]
                        or ""
                    ),
                    normalized_key=lr["normalized_key"],
                    prior=0.0,
                    reason="catalog_match",
                )
                f_score = self.backend.fast_score_candidates(phrase_for_line, [cand])[0].score
                prev = best_fast_by_song.get(sid)
                if prev is None or f_score > prev[0]:
                    best_fast_by_song[sid] = (f_score, cand, phrase_for_line)

            shortlist = sorted(
                best_fast_by_song.values(), key=lambda item: item[0], reverse=True
            )[:12]
            cat_min = max(min_confidence, 0.32)
            for _fast_sc, cand, phrase_for_line in shortlist:
                top_c = self.backend.score_candidates(phrase_for_line, [cand])[0]
                if top_c.score >= cat_min:
                    srow = meta_by_song[cand.song_id]
                    seen_ids.add(cand.song_id)
                    per_song.append(
                        {
                            "song_id": cand.song_id,
                            "title": srow["title"],
                            "section_id": cand.section_id,
                            "section_label": cand.section_label,
                            "line_index": cand.line_index,
                            "preview": cand.text,
                            "confidence": round(top_c.score, 4),
                            "is_active": cand.song_id == session.active_song_id,
                            "is_playlist": cand.song_id in playlist_ids,
                            "tempo_bpm": srow["tempo_bpm"],
                            "time_signature": srow["time_signature"],
                            "musical_key": srow["musical_key"],
                        }
                    )

        per_song.sort(key=lambda item: item["confidence"], reverse=True)
        return per_song[:limit]

    def _detect_voice_command(self, phrases: list[str]) -> str | None:
        command_patterns = [
            ("blank_screen", ["blank screen", "clear screen", "திரையை மறை"]),
            ("show_screen", ["show screen", "unblank", "திரையை காட்டு"]),
            (
                "next_chapter",
                ["next chapter", "அடுத்த அதிகாரம்", "adutha athigaram", "adutha adhikaram"],
            ),
            (
                "prev_chapter",
                [
                    "previous chapter",
                    "prev chapter",
                    "last chapter",
                    "முந்தைய அதிகாரம்",
                    "munthaiya athigaram",
                ],
            ),
            (
                "next_verse",
                ["next verse", "அடுத்த வசனம்", "அடுத்த வசனத்துக்கு", "adutha vasanam"],
            ),
            (
                "prev_verse",
                [
                    "previous verse",
                    "prev verse",
                    "last verse",
                    "முந்தைய வசனம்",
                    "munthaiya vasanam",
                ],
            ),
            (
                "next_slide",
                [
                    "next slide",
                    "next line",
                    "அடுத்த வரி",
                    "அடுத்தது",
                    "கீழே",
                    "adutha vari",
                    "aduththadhu",
                ],
            ),
            (
                "prev_slide",
                [
                    "previous slide",
                    "prev slide",
                    "previous line",
                    "prev line",
                    "முந்தைய வரி",
                    "முந்தையது",
                    "மேலே",
                    "munthaiya vari",
                ],
            ),
        ]
        for phrase in phrases:
            norm_p = normalize_key(phrase)
            for cmd, variants in command_patterns:
                for v in variants:
                    if normalize_key(v) in norm_p:
                        return cmd
        return None

    def _execute_voice_command(
        self, session: SessionManager, cmd: str, now_ms: float
    ) -> dict[str, Any]:
        if now_ms - self._last_advance_ms < 500:
            return {"action": "hold", "reason": "cooldown", "command": cmd}

        changed = False
        if cmd == "blank_screen":
            session.display_state = "blank"
            changed = True
        elif cmd == "show_screen":
            session.display_state = "active"
            changed = True
        elif cmd == "next_chapter":
            changed = session._step_chapter(1)
        elif cmd == "prev_chapter":
            changed = session._step_chapter(-1)
        elif cmd == "next_verse":
            if session.mode != "bible" and session.active_bible:
                session.mode = "bible"
            changed = session._step_line(1)
        elif cmd == "prev_verse":
            if session.mode != "bible" and session.active_bible:
                session.mode = "bible"
            changed = session._step_line(-1)
        elif cmd == "next_slide":
            changed = session._step_line(1)
        elif cmd == "prev_slide":
            changed = session._step_line(-1)

        if changed:
            self._last_advance_ms = now_ms
            if cmd != "blank_screen":
                session.display_state = "active"
            session.confidence = 0.99
            session._bump()
            return {"action": "voice_command", "command": cmd, "confidence": 0.99}
        return {"action": "hold", "reason": "command_no_target", "command": cmd}

    def _search_bible_quote(
        self, session: SessionManager, text: str
    ) -> tuple[str, int, int, int, float] | None:
        norm_in = normalize_key(text)
        if not norm_in:
            return None
        words = norm_in.split()
        unique_words = {w for w in words if len(w) >= 2}
        if len(unique_words) < 2 or len("".join(words)) < 12:
            return None
        tokens = sorted(
            {t for t in unique_words if len(t) >= 4},
            key=len,
            reverse=True,
        )[:4]
        if not tokens:
            return None
        merged_pairs = [
            words[i] + words[i + 1]
            for i in range(len(words) - 1)
            if len(words[i]) >= 2
            and len(words[i + 1]) >= 2
            and len(words[i] + words[i + 1]) >= 6
        ]

        rows: list[Any] = []
        try:
            # 0) Exact phrase FTS5 lookup first (instant hit on verbatim quotes)
            if len(norm_in) >= 10:
                try:
                    rows = session.conn.execute(
                        """
                        SELECT translation_code, book_number, chapter, verse, normalized_key
                        FROM bible_verses_fts
                        WHERE bible_verses_fts MATCH ?
                        ORDER BY bm25(bible_verses_fts)
                        LIMIT 60
                        """,
                        (f'"{norm_in}"',),
                    ).fetchall()
                except Exception:
                    rows = []
            if not rows:
                match_expr = " AND ".join(f'"{t}"' for t in tokens[:2])
                rows = session.conn.execute(
                    """
                    SELECT translation_code, book_number, chapter, verse, normalized_key
                    FROM bible_verses_fts
                    WHERE bible_verses_fts MATCH ?
                    ORDER BY bm25(bible_verses_fts)
                    LIMIT 120
                    """,
                    (match_expr,),
                ).fetchall()
            if not rows:
                or_terms = list(dict.fromkeys(tokens[:3] + merged_pairs[:3]))
                if or_terms:
                    or_expr = " OR ".join(f'"{t}"' for t in or_terms)
                    rows = session.conn.execute(
                        """
                        SELECT translation_code, book_number, chapter, verse, normalized_key
                        FROM bible_verses_fts
                        WHERE bible_verses_fts MATCH ?
                        ORDER BY bm25(bible_verses_fts)
                        LIMIT 120
                        """,
                        (or_expr,),
                    ).fetchall()
        except Exception:
            if len(tokens) >= 2:
                clauses = " AND ".join("v.normalized_key LIKE ?" for _ in tokens[:2])
                params = [f"%{t[:5]}%" for t in tokens[:2]]
            else:
                clauses = "v.normalized_key LIKE ?"
                params = [f"%{tokens[0][:5]}%"]
            rows = session.conn.execute(
                f"""
                SELECT t.code AS translation_code, v.book_number, v.chapter, v.verse, v.normalized_key
                FROM bible_verses v
                JOIN bible_translations t ON t.id = v.translation_id
                WHERE {clauses}
                LIMIT 400
                """,
                params,
            ).fetchall()

        active_b = session.active_bible or {}
        cur_book = active_b.get("book_number")
        cur_ch = active_b.get("chapter")
        cur_v = active_b.get("verse")
        cur_tr = active_b.get("translation_code")

        # Always include the active chapter's verses in the candidate pool so
        # reading verse N -> N+1 -> N+2 stays locked onto the current chapter
        # even if a phrase isn't in the global FTS top 120.
        seen_vkeys: set[tuple[str, int, int, int]] = set()
        merged_rows: list[Any] = []
        if cur_book and cur_ch:
            try:
                if cur_tr:
                    local_rows = session.conn.execute(
                        """
                        SELECT t.code AS translation_code, v.book_number, v.chapter, v.verse, v.normalized_key
                        FROM bible_verses v
                        JOIN bible_translations t ON t.id = v.translation_id
                        WHERE t.code = ? AND v.book_number = ? AND v.chapter = ?
                        ORDER BY v.verse ASC
                        """,
                        (cur_tr, cur_book, cur_ch),
                    ).fetchall()
                else:
                    local_rows = session.conn.execute(
                        """
                        SELECT t.code AS translation_code, v.book_number, v.chapter, v.verse, v.normalized_key
                        FROM bible_verses v
                        JOIN bible_translations t ON t.id = v.translation_id
                        WHERE v.book_number = ? AND v.chapter = ?
                        ORDER BY v.verse ASC
                        """,
                        (cur_book, cur_ch),
                    ).fetchall()
                for lr in local_rows:
                    vk = (lr["translation_code"], lr["book_number"], lr["chapter"], lr["verse"])
                    if vk not in seen_vkeys:
                        seen_vkeys.add(vk)
                        merged_rows.append(lr)
            except Exception:
                pass
        for r in rows:
            vk = (r["translation_code"], r["book_number"], r["chapter"], r["verse"])
            if vk not in seen_vkeys:
                seen_vkeys.add(vk)
                merged_rows.append(r)

        best: tuple[float, tuple[str, int, int, int]] | None = None
        best_is_local = False
        for r in merged_rows:
            is_local = bool(
                cur_book and cur_ch and r["book_number"] == cur_book and r["chapter"] == cur_ch
            )
            jaccard = ngram_similarity(norm_in, r["normalized_key"], n=3)
            contain = containment_similarity(r["normalized_key"], norm_in, n=3)
            w_edit = weighted_edit_similarity(norm_in, r["normalized_key"])
            exact_sub = bool(norm_in and norm_in in r["normalized_key"] and len(norm_in) >= 12)
            strong_phrase = (
                (len(words) >= 3 and contain >= 0.88)
                or exact_sub
            )
            if is_local:
                if not strong_phrase and w_edit < 0.56 and (contain < 0.45 or jaccard < 0.16):
                    continue
            else:
                if not strong_phrase and w_edit < 0.72 and (contain < 0.62 or jaccard < 0.25):
                    continue
            score = max(contain * 0.65 + jaccard * 0.35, w_edit * 0.92)
            if exact_sub:
                score = max(score, min(0.99, 0.94 + 0.01 * max(0, len(words) - 2)))
            elif strong_phrase:
                score = max(score, contain * 0.92)
            if is_local:
                if cur_v and r["verse"] == cur_v + 1:
                    score = min(1.0, score + 0.16)
                elif cur_v and r["verse"] in (cur_v + 2, cur_v + 3):
                    score = min(1.0, score + 0.11)
                else:
                    score = min(1.0, score + 0.08)
            if best is None or score > best[0]:
                best = (
                    score,
                    (r["translation_code"], r["book_number"], r["chapter"], r["verse"]),
                )
                best_is_local = is_local

        min_accept = 0.48 if (best_is_local or not (cur_book and cur_ch)) else 0.68
        if best and best[0] >= min_accept:
            tr_code, b_num, ch, vs = best[1]
            # Manual Lock: never jump to a different chapter/book by verse text
            if (
                getattr(session, "auto_switch_locked", False)
                and cur_book and cur_ch
                and (b_num != cur_book or ch != cur_ch)
            ):
                return None
            # Strong quotes (>= 0.72) jump immediately; only borderline off-chapter
            # guesses (< 0.72) need 2-chunk confirmation.
            if (
                cur_book and cur_ch
                and (b_num != cur_book or ch != cur_ch)
                and best[0] < 0.72
            ):
                bkey = ("bible", str(b_num), str(ch))
                if self._pending_switch_target == bkey:
                    self._pending_switch_count += 1
                else:
                    self._pending_switch_target = bkey
                    self._pending_switch_count = 1
                if self._pending_switch_count < 2:
                    return None
                self._pending_switch_target = None
                self._pending_switch_count = 0
            return (tr_code, b_num, ch, vs, round(best[0], 4))
        return None

    def _resolve_translation(
        self, session: SessionManager, book_num: int, chapter: int, verse: int
    ) -> str | None:
        preferred = ["TA", "TA_DEMO", "KJV"]
        for code in preferred:
            row = session.conn.execute(
                """
                SELECT 1 FROM bible_verses v
                JOIN bible_translations t ON t.id = v.translation_id
                WHERE t.code = ? AND v.book_number = ? AND v.chapter = ? AND v.verse = ?
                """,
                (code, book_num, chapter, verse),
            ).fetchone()
            if row:
                return code
        return None
