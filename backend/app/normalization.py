from __future__ import annotations

import re
import unicodedata

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_NON_ALNUM_SPACE_RE = re.compile(r"[^a-z0-9\s]")
_MULTI_SPACE_RE = re.compile(r"\s+")
_DOUBLED_CHAR_RE = re.compile(r"(.)\1+")

_LOANWORD_ALIASES = {
    "halleluiah": "aleluya",
    "hallelujah": "aleluya",
    "haleluya": "aleluya",
    "alleluya": "aleluya",
    "alleluia": "aleluya",
    "hosanna": "osana",
    "osanna": "osana",
    "jesus": "yesu",
    "yeshu": "yesu",
    "yesuve": "yesuve",
    "yesuvae": "yesuve",
    "christ": "kiristu",
    "christhu": "kiristu",
    "kristhu": "kiristu",
    "kristu": "kiristu",
    "kiristu": "kiristu",
    "amen": "amen",
    "aamen": "amen",
    "aameen": "amen",
    "psalms": "sankitam",
    "psalm": "sankitam",
    "sangeetham": "sankitam",
    "krupai": "kirupai",
    "krubai": "kirupai",
    "krupa": "kirupai",
    "kirupa": "kirupai",
    "kirupai": "kirupai",
    "kirubai": "kirupai",
    "stotram": "stotiram",
    "sthothiram": "stotiram",
    "stothiram": "stotiram",
    "sthothram": "stotiram",
    "nandri": "nanri",
    "nanri": "nanri",
    "nandriyal": "nanriyal",
    "aradhana": "aratanai",
    "arathanai": "aratanai",
    "aradhanai": "aratanai",
    "aaradhana": "aratanai",
    "aarathanai": "aratanai",
    "aaradhanai": "aratanai",
    "parisutha": "parishuta",
    "parishutha": "parishuta",
    "parisuththa": "parishuta",
    "jeevan": "sivan",
    "jivan": "sivan",
    "raththam": "ratam",
    "ratham": "ratam",
    "raththaththaal": "ratatal",
    "siluvai": "siluve",
    "siluva": "siluve",
    "deva": "teva",
    "daeva": "teva",
    "devane": "tevane",
    "daevane": "tevane",
    "karthar": "kartar",
    "karththar": "kartar",
    "kartharae": "kartare",
    "karthare": "kartare",
    "ummai": "ume",
    "umai": "ume",
    "ummaye": "umeye",
    "ummaiyae": "umeye",
}

_TAMIL_VOWELS = {
    "அ": "a",
    "ஆ": "aa",
    "இ": "i",
    "ஈ": "ii",
    "உ": "u",
    "ஊ": "uu",
    "எ": "e",
    "ஏ": "e",
    "ஐ": "ai",
    "ஒ": "o",
    "ஓ": "o",
    "ஔ": "au",
    "ஃ": "",
}

_TAMIL_VOWEL_SIGNS = {
    "ா": "aa",
    "ி": "i",
    "ீ": "ii",
    "ு": "u",
    "ூ": "uu",
    "ெ": "e",
    "ே": "e",
    "ை": "ai",
    "ொ": "o",
    "ோ": "o",
    "ௌ": "au",
    "்": "",
}

_TAMIL_CONSONANTS = {
    "க": "k",
    "ங": "n",
    "ச": "s",
    "ஞ": "n",
    "ட": "t",
    "ண": "n",
    "த": "t",
    "ந": "n",
    "ப": "p",
    "ம": "m",
    "ய": "y",
    "ர": "r",
    "ல": "l",
    "வ": "v",
    "ழ": "l",
    "ள": "l",
    "ற": "r",
    "ன": "n",
    "ஜ": "j",
    "ஶ": "s",
    "ஷ": "s",
    "ஸ": "s",
    "ஹ": "h",
}

_VIRAMA = "்"


def clean_unicode(text: str) -> str:
    if not text:
        return ""
    nfc = unicodedata.normalize("NFC", text)
    cleaned = _ZERO_WIDTH_RE.sub("", nfc)
    return _MULTI_SPACE_RE.sub(" ", cleaned).strip()


def transliterate_tamil(text: str) -> str:
    chars = list(clean_unicode(text))
    out: list[str] = []
    i = 0
    n = len(chars)
    while i < n:
        ch = chars[i]
        if ch in _TAMIL_CONSONANTS:
            cons = _TAMIL_CONSONANTS[ch]
            if ch == "க" and i + 2 < n and chars[i + 1] == _VIRAMA and chars[i + 2] == "ஷ":
                cons = "ks"
                i += 2
            if i + 1 < n and chars[i + 1] in _TAMIL_VOWEL_SIGNS:
                sign = chars[i + 1]
                out.append(cons + _TAMIL_VOWEL_SIGNS[sign])
                i += 2
            else:
                out.append(cons + "a")
                i += 1
        elif ch in _TAMIL_VOWELS:
            out.append(_TAMIL_VOWELS[ch])
            i += 1
        elif ch in _TAMIL_VOWEL_SIGNS:
            out.append(_TAMIL_VOWEL_SIGNS[ch])
            i += 1
        else:
            out.append(ch.lower())
            i += 1
    return "".join(out)


def _fold_phonetic_token(token: str) -> str:
    if token.isdigit():
        return token
    if token in _LOANWORD_ALIASES:
        token = _LOANWORD_ALIASES[token]

    token = token.replace("ksh", "ks")
    token = token.replace("zh", "l")
    token = token.replace("dh", "t").replace("th", "t")
    token = token.replace("bh", "b").replace("ph", "p")
    token = token.replace("kh", "k").replace("gh", "g")
    token = token.replace("ch", "s").replace("sh", "s")
    token = token.replace("nh", "n")

    token = token.replace("d", "t")
    token = token.replace("b", "p")
    token = token.replace("g", "k")
    token = token.replace("j", "s")
    token = token.replace("w", "v")
    token = token.replace("f", "p")
    token = token.replace("z", "l")
    token = token.replace("c", "k")
    token = token.replace("nr", "n")
    token = token.replace("nd", "n")
    token = token.replace("nt", "n")

    token = token.replace("aa", "a")
    token = token.replace("ee", "i").replace("ii", "i").replace("ie", "i")
    token = token.replace("oo", "u").replace("uu", "u")
    token = token.replace("ae", "e").replace("ea", "e").replace("ai", "e").replace("ei", "e").replace("ey", "e").replace("ay", "e")
    token = token.replace("au", "o").replace("ou", "o")

    token = re.sub(r"([bcdfghjklmnpqrstvwxyz])h", r"\1", token)
    token = _DOUBLED_CHAR_RE.sub(r"\1", token)
    return token


def normalize_key(text: str, collapse_spaces: bool = False) -> str:
    if not text:
        return ""
    translit = transliterate_tamil(text)
    stripped = _NON_ALNUM_SPACE_RE.sub(" ", translit)
    tokens = [_fold_phonetic_token(tok) for tok in stripped.split() if tok]
    if collapse_spaces:
        return "".join(tokens)
    return " ".join(tokens)


def char_ngrams(text: str, n: int = 3) -> set[str]:
    key = normalize_key(text, collapse_spaces=True)
    if not key:
        return set()
    if len(key) < n:
        return {key}
    return {key[i : i + n] for i in range(len(key) - n + 1)}


def ngram_similarity(a: str, b: str, n: int = 3) -> float:
    ga = char_ngrams(a, n=n)
    gb = char_ngrams(b, n=n)
    if not ga or not gb:
        return 0.0
    inter = len(ga & gb)
    union = len(ga | gb)
    return inter / union if union else 0.0


def containment_similarity(spoken: str, candidate: str, n: int = 3) -> float:
    gs = char_ngrams(spoken, n=n)
    gc = char_ngrams(candidate, n=n)
    if not gs or not gc:
        return 0.0
    return len(gs & gc) / len(gc)


def token_prefix_similarity(spoken: str, candidate: str, prefix_len: int = 4) -> float:
    s_tokens = [t for t in normalize_key(spoken).split() if len(t) >= 2]
    c_tokens = [t for t in normalize_key(candidate).split() if len(t) >= 2]
    if not s_tokens or not c_tokens:
        return 0.0
    s_prefixes = {t[:prefix_len] for t in s_tokens}
    hits = 0
    for ct in c_tokens:
        cp = ct[:prefix_len]
        if cp in s_prefixes or any(st.startswith(cp) or ct.startswith(st[:prefix_len]) for st in s_tokens):
            hits += 1
    return hits / len(c_tokens)


def levenshtein_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr[j] = min(
                prev[j] + 1,
                curr[j - 1] + 1,
                prev[j - 1] + cost,
            )
        prev = curr
    return prev[-1]


def edit_similarity(a: str, b: str) -> float:
    ka = normalize_key(a, collapse_spaces=True)
    kb = normalize_key(b, collapse_spaces=True)
    if not ka or not kb:
        return 0.0
    max_len = max(len(ka), len(kb))
    return 1.0 - levenshtein_distance(ka, kb) / max_len


_TAMIL_CONFUSION_PAIRS: frozenset[frozenset[str]] = frozenset(
    frozenset((x, y))
    for x, y in (
        ("p", "v"),
        ("p", "m"),
        ("m", "n"),
        ("k", "h"),
        ("k", "s"),
        ("t", "s"),
        ("r", "l"),
        ("y", "i"),
        ("e", "i"),
        ("o", "u"),
        ("a", "e"),
    )
)


def weighted_levenshtein_distance(a: str, b: str, confusion_cost: float = 0.3) -> float:
    if a == b:
        return 0.0
    if not a:
        return float(len(b))
    if not b:
        return float(len(a))
    if len(a) < len(b):
        a, b = b, a
    prev = [float(j) for j in range(len(b) + 1)]
    for i, ca in enumerate(a, 1):
        curr = [float(i)] + [0.0] * len(b)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                sub = 0.0
            elif frozenset((ca, cb)) in _TAMIL_CONFUSION_PAIRS:
                sub = confusion_cost
            else:
                sub = 1.0
            curr[j] = min(prev[j] + 1.0, curr[j - 1] + 1.0, prev[j - 1] + sub)
        prev = curr
    return prev[-1]


def weighted_edit_similarity(a: str, b: str) -> float:
    ka = normalize_key(a, collapse_spaces=True)
    kb = normalize_key(b, collapse_spaces=True)
    if not ka or not kb:
        return 0.0
    max_len = max(len(ka), len(kb))
    return max(0.0, 1.0 - weighted_levenshtein_distance(ka, kb) / max_len)


def tamil_syllables(text: str) -> list[str]:
    chars = list(clean_unicode(text))
    units: list[str] = []
    i = 0
    n = len(chars)
    while i < n:
        ch = chars[i]
        if ch.isspace() or (not ch.isalnum() and ch not in _TAMIL_CONSONANTS and ch not in _TAMIL_VOWELS):
            i += 1
            continue
        if ch in _TAMIL_CONSONANTS and i + 1 < n and chars[i + 1] in _TAMIL_VOWEL_SIGNS:
            units.append(ch + chars[i + 1])
            i += 2
        else:
            units.append(ch.lower())
            i += 1
    return units


def syllable_similarity(a: str, b: str) -> float:
    sa = set(tamil_syllables(a))
    sb = set(tamil_syllables(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


_VOWELS_DROP = set("aeiou")


def consonant_skeleton(text: str) -> str:
    key = normalize_key(text, collapse_spaces=True)
    if not key:
        return ""
    return "".join(ch for ch in key if ch.isalpha() and ch not in _VOWELS_DROP)


def consonant_similarity(a: str, b: str) -> float:
    ca = consonant_skeleton(a)
    cb = consonant_skeleton(b)
    if not ca or not cb:
        return 0.0
    return 1.0 - levenshtein_distance(ca, cb) / max(len(ca), len(cb))
