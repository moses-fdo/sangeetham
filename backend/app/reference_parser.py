from __future__ import annotations

import re
from dataclasses import dataclass

from .normalization import (
    edit_similarity,
    ngram_similarity,
    normalize_key,
    syllable_similarity,
    weighted_edit_similarity,
)


@dataclass(frozen=True)
class ParsedReference:
    book_number: int
    chapter: int
    verse: int | None
    confidence: float
    matched_alias: str


_RAW_BOOK_ALIASES: dict[int, list[str]] = {
    1: ['genesis', 'gen', 'ஆதியாகமம்', 'ஆதியாகமும்', 'aathiyagamam', 'athiyagamam'],
    2: ['exodus', 'ex', 'exo', 'யாத்திராகமம்', 'யாத்திராகமும்', 'yaaththiragamam'],
    3: ['leviticus', 'lev', 'லேவியராகமம்', 'லேவியராகமும்', 'leviyaragamam'],
    4: ['numbers', 'num', 'எண்ணாகமம்', 'எண்ணாகமும்', 'ennagamam'],
    5: ['deuteronomy', 'deut', 'dt', 'உபாகமம்', 'உபாகமும்', 'ubagamam'],
    6: ['joshua', 'josh', 'jos', 'யோசுவா', 'yosuva'],
    7: ['judges', 'judg', 'jdg', 'நியாயாதிபதிகள்', 'niyayathipathigal'],
    8: ['ruth', 'rut', 'ரூத்', 'ruthu'],
    9: [
        '1 samuel', '1sam', '1 sam', 'first samuel', '1 சாமுவேல்', 'ஒன்று சாமுவேல்',
        'ஒன்னு சாமுவேல்', 'ஒண்ணு சாமுவேல்', 'முதலாம் சாமுவேல்', 'onru samuel', 'onnu samuel',
    ],
    10: [
        '2 samuel', '2sam', '2 sam', 'second samuel', '2 சாமுவேல்', 'இரண்டு சாமுவேல்',
        'ரெண்டு சாமுவேல்', 'இரண்டாம் சாமுவேல்', 'rendu samuel',
    ],
    11: [
        '1 kings', '1kgs', '1 kgs', 'first kings', '1 இராஜாக்கள்', '1 ராஜாக்கள்',
        'ஒன்று இராஜாக்கள்', 'ஒன்று ராஜாக்கள்', 'ஒன்னு இராஜாக்கள்', 'ஒன்னு ராஜாக்கள்',
        'ஒண்ணு ராஜாக்கள்', 'முதலாம் இராஜாக்கள்', 'முதலாம் ராஜாக்கள்',
    ],
    12: [
        '2 kings', '2kgs', '2 kgs', 'second kings', '2 இராஜாக்கள்', '2 ராஜாக்கள்',
        'இரண்டு இராஜாக்கள்', 'இரண்டு ராஜாக்கள்', 'ரெண்டு இராஜாக்கள்', 'ரெண்டு ராஜாக்கள்',
        'இரண்டாம் இராஜாக்கள்', 'இரண்டாம் ராஜாக்கள்',
    ],
    13: [
        '1 chronicles', '1chr', '1 chr', '1chron', 'first chronicles', '1 நாளாகமம்',
        '1 நாளாகம்', 'ஒன்று நாளாகமம்', 'ஒன்று நாளாகம்', 'ஒன்னு நாளாகமம்', 'ஒன்னு நாளாகம்',
        'ஒண்ணு நாளாகமம்', 'முதலாம் நாளாகமம்', 'நாளாகமும்', 'onru nalagamam',
    ],
    14: [
        '2 chronicles', '2chr', '2 chr', '2chron', 'second chronicles', '2 நாளாகமம்',
        '2 நாளாகம்', 'இரண்டு நாளாகமம்', 'இரண்டு நாளாகம்', 'ரெண்டு நாளாகமம்', 'ரெண்டு நாளாகம்',
        'இரண்டாம் நாளாகமம்',
    ],
    15: ['ezra', 'ezr', 'எஸ்றா', 'esra'],
    16: ['nehemiah', 'neh', 'நெகேமியா', 'negemiya', 'nehemiya'],
    17: ['esther', 'est', 'எஸ்தர்', 'esthar'],
    18: ['job', 'யோபு', 'yobu'],
    19: ['psalms', 'psalm', 'psa', 'ps', 'sang', 'சங்கீதம்', 'சங்கிதம்', 'sangeetham', 'sankitham', 'sankitam', 'sangeetam'],
    20: ['proverbs', 'prov', 'pro', 'நீதிமொழிகள்', 'neethimozhigal'],
    21: ['ecclesiastes', 'eccl', 'ecc', 'பிரசங்கி', 'pirasangi'],
    22: ['song of solomon', 'song of songs', 'sos', 'உன்னதப்பாட்டு', 'unnathappattu'],
    23: ['isaiah', 'isa', 'ஏசாயா', 'esaaya', 'yesaya'],
    24: ['jeremiah', 'jer', 'எரேமியா', 'eremiya'],
    25: ['lamentations', 'lam', 'புலம்பல்', 'pulambal'],
    26: ['ezekiel', 'ezek', 'eze', 'எசேக்கியேல்', 'esekkiyel'],
    27: ['daniel', 'dan', 'தானியேல்', 'thaniyel'],
    28: ['hosea', 'hos', 'ஓசியா', 'osiya'],
    29: ['joel', 'joe', 'யோவேல்', 'yovel'],
    30: ['amos', 'amo', 'ஆமோஸ்', 'aamos'],
    31: ['obadiah', 'obad', 'oba', 'ஒபதியா', 'obathiya'],
    32: ['jonah', 'jon', 'யோனா', 'yona'],
    33: ['micah', 'mic', 'மீகா', 'meega'],
    34: ['nahum', 'nah', 'நாகூம்', 'nagoom'],
    35: ['habakkuk', 'hab', 'ஆபகூக்', 'aabagook'],
    36: ['zephaniah', 'zeph', 'zep', 'செப்பனியா', 'seppaniya'],
    37: ['haggai', 'hag', 'ஆகாய்', 'aagai'],
    38: ['zechariah', 'zech', 'zec', 'சகரியா', 'sagariya'],
    39: ['malachi', 'mal', 'மல்கியா', 'malgiya'],
    40: ['matthew', 'matt', 'mat', 'math', 'மத்தேயு', 'mattheyu', 'mathew', 'matheyu'],
    41: ['mark', 'mrk', 'mk', 'மாற்கு', 'maarku'],
    42: ['luke', 'luk', 'lk', 'லூக்கா', 'லுூக்கா', 'lukkaa', 'luka'],
    43: ['john', 'jhn', 'jn', 'யோவான்', 'yohaan', 'yovaan', 'yovan', 'yoh'],
    44: ['acts', 'act', 'அப்போஸ்தலர்', 'அப்போஸ்தலருடைய நடபடிகள்', 'apposthalar'],
    45: ['romans', 'rom', 'ரோமர்', 'romar'],
    46: [
        '1 corinthians', '1cor', '1 cor', 'first corinthians', '1 கொரிந்தியர்',
        'ஒன்று கொரிந்தியர்', 'ஒன்னு கொரிந்தியர்', 'ஒண்ணு கொரிந்தியர்', 'முதலாம் கொரிந்தியர்',
    ],
    47: [
        '2 corinthians', '2cor', '2 cor', 'second corinthians', '2 கொரிந்தியர்',
        'இரண்டு கொரிந்தியர்', 'ரெண்டு கொரிந்தியர்', 'இரண்டாம் கொரிந்தியர்',
    ],
    48: ['galatians', 'gal', 'கலாத்தியர்', 'kalaththiyar'],
    49: ['ephesians', 'eph', 'எபேசியர்', 'epesiyar'],
    50: ['philippians', 'phil', 'php', 'பிலிப்பியர்', 'pilippiyar'],
    51: ['colossians', 'col', 'கொலோசெயர்', 'koloseyar'],
    52: [
        '1 thessalonians', '1thes', '1 தெசலோனிக்கேயர்', 'ஒன்று தெசலோனிக்கேயர்',
        'ஒன்னு தெசலோனிக்கேயர்', 'முதலாம் தெசலோனிக்கேயர்',
    ],
    53: [
        '2 thessalonians', '2thes', '2 தெசலோனிக்கேயர்', 'இரண்டு தெசலோனிக்கேயர்',
        'ரெண்டு தெசலோனிக்கேயர்', 'இரண்டாம் தெசலோனிக்கேயர்',
    ],
    54: [
        '1 timothy', '1tim', '1 தீமோத்தேயு', 'ஒன்று தீமோத்தேயு',
        'ஒன்னு தீமோத்தேயு', 'முதலாம் தீமோத்தேயு',
    ],
    55: [
        '2 timothy', '2tim', '2 தீமோத்தேயு', 'இரண்டு தீமோத்தேயு',
        'ரெண்டு தீமோத்தேயு', 'இரண்டாம் தீமோத்தேயு',
    ],
    56: ['titus', 'tit', 'தீத்து', 'theeththu'],
    57: ['philemon', 'phlm', 'பிலேமோன்', 'pilemon'],
    58: ['hebrews', 'heb', 'எபிரெயர்', 'ebireyar'],
    59: ['james', 'jas', 'யாக்கோபு', 'yaakkobu'],
    60: [
        '1 peter', '1pet', '1 பேதுரு', 'ஒன்று பேதுரு',
        'ஒன்னு பேதுரு', 'முதலாம் பேதுரு',
    ],
    61: [
        '2 peter', '2pet', '2 பேதுரு', 'இரண்டு பேதுரு',
        'ரெண்டு பேதுரு', 'இரண்டாம் பேதுரு',
    ],
    62: [
        '1 john', '1jn', '1 யோவான்', 'ஒன்று யோவான்',
        'ஒன்னு யோவான்', 'முதலாம் யோவான்',
    ],
    63: [
        '2 john', '2jn', '2 யோவான்', 'இரண்டு யோவான்',
        'ரெண்டு யோவான்', 'இரண்டாம் யோவான்',
    ],
    64: [
        '3 john', '3jn', '3 யோவான்', 'மூன்று யோவான்',
        'மூணு யோவான்', 'மூன்றாம் யோவான்',
    ],
    65: ['jude', 'jud', 'யூதா', 'yutha'],
    66: ['revelation', 'rev', 'வெளிப்படுத்தின விசேஷம்', 'வெளிப்படுத்தல்', 'velippaduththal'],
}

_NORMALIZED_BOOK_ALIASES: list[tuple[str, int, str]] = []
for _num, _aliases in _RAW_BOOK_ALIASES.items():
    for _alias in _aliases:
        _norm = normalize_key(_alias)
        if _norm:
            _NORMALIZED_BOOK_ALIASES.append((_norm, _num, _alias))
_NORMALIZED_BOOK_ALIASES.sort(key=lambda item: len(item[0]), reverse=True)

_FUZZY_ALIAS_INDEX: list[tuple[str, int, str, bool]] = [
    (_norm.replace(" ", ""), _num, _alias, any("\u0b80" <= ch <= "\u0bff" for ch in _alias))
    for _norm, _num, _alias in _NORMALIZED_BOOK_ALIASES
    if len(_norm.replace(" ", "")) >= 6
]

_NUMBER_WORDS: dict[str, int] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100,
    normalize_key("ஒன்று"): 1, normalize_key("ஒண்ணு"): 1, normalize_key("ஒன்னு"): 1,
    normalize_key("onru"): 1, normalize_key("onnu"): 1,
    normalize_key("இரண்டு"): 2, normalize_key("ரெண்டு"): 2, normalize_key("irandu"): 2, normalize_key("rendu"): 2,
    normalize_key("மூன்று"): 3, normalize_key("மூணு"): 3, normalize_key("moondru"): 3, normalize_key("moonu"): 3,
    normalize_key("நான்கு"): 4, normalize_key("நாலு"): 4, normalize_key("naangu"): 4, normalize_key("naalu"): 4,
    normalize_key("ஐந்து"): 5, normalize_key("அஞ்சு"): 5, normalize_key("ainthu"): 5, normalize_key("anju"): 5,
    normalize_key("ஆறு"): 6, normalize_key("aaru"): 6,
    normalize_key("ஏழு"): 7, normalize_key("ezhu"): 7,
    normalize_key("எட்டு"): 8, normalize_key("ettu"): 8,
    normalize_key("ஒன்பது"): 9, normalize_key("onbathu"): 9,
    normalize_key("பத்து"): 10, normalize_key("paththu"): 10,
    normalize_key("பதினொன்று"): 11, normalize_key("பதினொண்ணு"): 11, normalize_key("பதினொன்னு"): 11, normalize_key("pathinonnu"): 11,
    normalize_key("பன்னிரண்டு"): 12, normalize_key("பன்னிரெண்டு"): 12, normalize_key("பன்னெண்டு"): 12, normalize_key("pannirendu"): 12,
    normalize_key("பதின்மூன்று"): 13, normalize_key("பதிமூன்று"): 13, normalize_key("பதிமூணு"): 13, normalize_key("pathimoonu"): 13,
    normalize_key("பதினான்கு"): 14, normalize_key("பதினாலு"): 14, normalize_key("pathinaalu"): 14,
    normalize_key("பதினைந்து"): 15, normalize_key("பதினஞ்சு"): 15, normalize_key("pathinainthu"): 15,
    normalize_key("பதினாறு"): 16, normalize_key("pathinaaru"): 16,
    normalize_key("பதினேழு"): 17, normalize_key("pathinezhu"): 17,
    normalize_key("பதினெட்டு"): 18, normalize_key("pathinettu"): 18,
    normalize_key("பத்தொன்பது"): 19, normalize_key("பத்தொம்பது"): 19, normalize_key("paththonbathu"): 19,
    normalize_key("இருபது"): 20, normalize_key("irupathu"): 20, normalize_key("இருபத்தி"): 20, normalize_key("இருபத்து"): 20, normalize_key("irubaththi"): 20,
    normalize_key("இருபத்தொன்று"): 21, normalize_key("இருபத்தொண்ணு"): 21, normalize_key("இருபத்திரண்டு"): 22, normalize_key("இருபத்திமூன்று"): 23,
    normalize_key("இருபத்துமூன்று"): 23, normalize_key("இருபத்திநான்கு"): 24, normalize_key("இருபத்தைந்து"): 25,
    normalize_key("இருபத்தாறு"): 26, normalize_key("இருபத்தேழு"): 27, normalize_key("இருபத்தெட்டு"): 28, normalize_key("இருபத்தொன்பது"): 29,
    normalize_key("முப்பது"): 30, normalize_key("முப்பத்தி"): 30, normalize_key("முப்பத்து"): 30, normalize_key("muppathu"): 30,
    normalize_key("முப்பத்தொன்று"): 31, normalize_key("முப்பத்திரண்டு"): 32, normalize_key("முப்பத்துமூன்று"): 33, normalize_key("முப்பத்தெட்டு"): 38,
    normalize_key("நாற்பது"): 40, normalize_key("நாற்பத்தி"): 40, normalize_key("நாற்பத்து"): 40, normalize_key("naarpadhu"): 40,
    normalize_key("ஐம்பது"): 50, normalize_key("ஐம்பத்தி"): 50, normalize_key("ஐம்பத்து"): 50, normalize_key("அம்பது"): 50,
    normalize_key("அறுபது"): 60, normalize_key("அறுபத்தி"): 60, normalize_key("அறுபத்து"): 60,
    normalize_key("எழுபது"): 70, normalize_key("எழுபத்தி"): 70, normalize_key("எழுபத்து"): 70,
    normalize_key("எண்பது"): 80, normalize_key("எண்பத்தி"): 80, normalize_key("எண்பத்து"): 80, normalize_key("எம்பது"): 80,
    normalize_key("தொண்ணூறு"): 90, normalize_key("தொண்ணூற்றி"): 90, normalize_key("தொண்ணூற்று"): 90, normalize_key("தொண்ணூத்தி"): 90,
    normalize_key("நூறு"): 100, normalize_key("நூத்தி"): 100, normalize_key("நூற்றி"): 100, normalize_key("நூற்று"): 100, normalize_key("nooththi"): 100, normalize_key("noorththi"): 100,
}

_SKIP_WORDS = {
    normalize_key("chapter"),
    normalize_key("verse"),
    normalize_key("vs"),
    normalize_key("v"),
    normalize_key("அதிகாரம்"),
    normalize_key("வசனம்"),
    normalize_key("athigaram"),
    normalize_key("vasanam"),
}


def _extract_numbers(normalized_tail: str) -> list[int]:
    tokens = [t for t in normalized_tail.split() if t and t not in _SKIP_WORDS]
    nums: list[int] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isdigit():
            nums.append(int(tok))
            i += 1
            continue
        if tok in _NUMBER_WORDS:
            val = _NUMBER_WORDS[tok]
            while i + 1 < len(tokens) and tokens[i + 1] in _NUMBER_WORDS:
                nxt = _NUMBER_WORDS[tokens[i + 1]]
                if val == 100 and nxt < 100:
                    val += nxt
                    i += 1
                elif 100 <= val < 200 and val % 10 == 0 and nxt < 10:
                    val += nxt
                    i += 1
                elif val >= 20 and val % 10 == 0 and val < 100 and nxt < 10:
                    val += nxt
                    i += 1
                else:
                    break
            nums.append(val)
        i += 1
    return nums


_CUSTOM_ALIASES: list[tuple[str, int, int | None, int | None, str]] = []


def set_custom_aliases(items: list[dict]) -> None:
    parsed: list[tuple[str, int, int | None, int | None, str]] = []
    for item in items:
        raw = str(item.get("phrase_raw") or item.get("phrase") or "").strip()
        norm = normalize_key(re.sub(r"[:.,;\-/]", " ", raw))
        book_num = int(item.get("book_number") or 0)
        if not norm or not (1 <= book_num <= 66):
            continue
        ch = item.get("chapter")
        vs = item.get("verse")
        ch_val = int(ch) if ch is not None and int(ch) >= 1 else None
        vs_val = int(vs) if vs is not None and int(vs) >= 1 else None
        parsed.append((norm, book_num, ch_val, vs_val, raw))
    parsed.sort(key=lambda x: len(x[0]), reverse=True)
    global _CUSTOM_ALIASES
    _CUSTOM_ALIASES = parsed


def parse_bible_reference(text: str) -> ParsedReference | None:
    if not text or not text.strip():
        return None

    cleaned = re.sub(r"[:.,;\-/]", " ", text)
    norm_full = normalize_key(cleaned)
    if not norm_full:
        return None

    padded_full = f" {norm_full} "

    for alias_norm, book_num, ch_val, vs_val, alias_raw in _CUSTOM_ALIASES:
        if norm_full == alias_norm and ch_val is not None:
            return ParsedReference(
                book_number=book_num,
                chapter=ch_val,
                verse=vs_val,
                confidence=0.99,
                matched_alias=alias_raw,
            )
        needle = f" {alias_norm} "
        idx = padded_full.find(needle)
        if idx != -1:
            if ch_val is not None:
                return ParsedReference(
                    book_number=book_num,
                    chapter=ch_val,
                    verse=vs_val,
                    confidence=0.95,
                    matched_alias=alias_raw,
                )
            tail_nums = _extract_numbers(padded_full[idx + len(needle) - 1 :])
            if tail_nums:
                return ParsedReference(
                    book_number=book_num,
                    chapter=tail_nums[0],
                    verse=tail_nums[1] if len(tail_nums) >= 2 else None,
                    confidence=0.94,
                    matched_alias=alias_raw,
                )

    best_match = None
    for norm_alias, book_num, raw_alias in _NORMALIZED_BOOK_ALIASES:
        needle = f" {norm_alias} "
        idx = padded_full.find(needle)
        if idx != -1:
            end_idx = idx + len(needle) - 1
            best_match = (idx, book_num, raw_alias, end_idx)
            break

    if not best_match:
        words = norm_full.split()
        alias_by_collapsed = {
            a.replace(" ", ""): (b, raw)
            for a, b, raw in _NORMALIZED_BOOK_ALIASES
            if len(a.replace(" ", "")) >= 5
        }
        for i in range(len(words)):
            for span in (3, 2):
                if i + span <= len(words):
                    merged = "".join(words[i : i + span])
                    if merged in alias_by_collapsed:
                        book_num, raw_alias = alias_by_collapsed[merged]
                        tail = " ".join(words[i + span :])
                        padded_full = f" {merged} {tail} "
                        best_match = (0, book_num, raw_alias, len(merged) + 2)
                        break
            if best_match:
                break

    if not best_match:
        words = norm_full.split()
        best_fuzzy = None
        for i in range(len(words)):
            for span in (3, 2, 1):
                if i + span > len(words):
                    continue
                merged = "".join(words[i : i + span])
                if len(merged) < 6:
                    continue
                for alias_c, book_num, raw_alias, alias_syls in _FUZZY_ALIAS_INDEX:
                    if abs(len(merged) - len(alias_c)) > max(3, int(len(alias_c) * 0.4)):
                        continue
                    sim = max(
                        ngram_similarity(merged, alias_c, n=3),
                        edit_similarity(merged, alias_c),
                        weighted_edit_similarity(merged, alias_c),
                    )
                    if sim < 0.68 and alias_syls:
                        raw_span = " ".join(text.split()[i : i + span])
                        sim = max(sim, syllable_similarity(raw_span, raw_alias))
                    if sim >= 0.68 and (best_fuzzy is None or sim > best_fuzzy[0]):
                        best_fuzzy = (sim, book_num, i + span, raw_alias)
        if best_fuzzy:
            _, book_num, end_word_idx, raw_alias = best_fuzzy
            tail = " ".join(words[end_word_idx:])
            padded_full = f" _ {tail} "
            best_match = (0, book_num, raw_alias, 3)

    if not best_match:
        return None

    _, book_num, raw_alias, end_idx = best_match
    tail = padded_full[end_idx:].strip()
    nums = _extract_numbers(tail)
    if not nums:
        return None

    chapter = nums[0]
    verse = nums[1] if len(nums) >= 2 else None
    if chapter <= 0 or (verse is not None and verse <= 0):
        return None

    confidence = 0.92 if verse is not None else 0.76
    return ParsedReference(
        book_number=book_num,
        chapter=chapter,
        verse=verse,
        confidence=confidence,
        matched_alias=raw_alias,
    )
