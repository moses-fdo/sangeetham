from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date

from .db import rebuild_song_fts_index
from .normalization import normalize_key

SAMPLE_SONGS = [
    {
        "id": "song-001",
        "title": "கிருபையின் ஒளி (Light of Grace - Demo)",
        "language": "mixed",
        "alternate_titles": ["Kirubaiyin Oli", "Light of Grace"],
        "keywords": "kirubai oli grace light amen",
        "default_arrangement": ["V1", "C", "V2", "C"],
        "license_status": "church_owned",
        "source_attribution": "Synthetic PoC fixture for Sangeetham",
        "sections": [
            {
                "id": "sec-001-v1",
                "section_type": "verse",
                "label": "V1",
                "lines": [
                    ("காலை ஒளி போல உமது கிருபை வந்தது", "Kaalai oli pola umathu kirubai vanthathu", "Like morning light Your grace has come"),
                    ("இருள் நீங்கி என் உள்ளம் பாடுகிறது", "Irul neengi en ullam paadugirathu", "Darkness fades and my heart sings"),
                    ("உமது நாமம் என்றும் உயர்ந்தது", "Umathu naamam endrum uyarnthathu", "Your name is forever lifted high"),
                ],
            },
            {
                "id": "sec-001-c",
                "section_type": "chorus",
                "label": "C",
                "lines": [
                    ("அல்லேலூயா துதி பாடுவேன்", "Alleluya thuthi paaduven", "Hallelujah I will sing praise"),
                    ("என்றென்றும் உம்மைப் போற்றுவேன்", "Endrendrum ummai potruven", "Forever I will honor You"),
                ],
            },
            {
                "id": "sec-001-v2",
                "section_type": "verse",
                "label": "V2",
                "lines": [
                    ("புயலின் நடுவிலும் அமைதி தருவீர்", "Puyalin naduvilum amaithi tharuveer", "Even in the storm You give peace"),
                    ("என் பாதையை நித்தம் நடத்துவீர்", "En paathaiyai niththam nadaththuveer", "You guide my path every day"),
                    ("உம் அன்பில் நிலைத்து நிற்பேன்", "Um anbil nilaiththu nirpen", "I will stand firm in Your love"),
                ],
            },
        ],
    },
    {
        "id": "song-002",
        "title": "நன்றி சொல்லி பாடுவோம் (Song of Thanks - Demo)",
        "language": "ta",
        "alternate_titles": ["Nandri Solli Paaduvom", "Song of Thanks"],
        "keywords": "nandri thuthi paaduvom thanks praise",
        "default_arrangement": ["V1", "C", "B", "C"],
        "license_status": "church_owned",
        "source_attribution": "Synthetic PoC fixture for Sangeetham",
        "sections": [
            {
                "id": "sec-002-v1",
                "section_type": "verse",
                "label": "V1",
                "lines": [
                    ("நன்மை செய்தீர் நன்றி சொல்லுவேன்", "Nanmai seytheer nandri solluven", "You have done good, I give thanks"),
                    ("வாழ்வின் ஒவ்வொரு நாளும் பாடுவேன்", "Vaazhvin ovvoru naalum paaduven", "Every day of my life I will sing"),
                ],
            },
            {
                "id": "sec-002-c",
                "section_type": "chorus",
                "label": "C",
                "lines": [
                    ("நன்றி நன்றி தேவா", "Nandri nandri Deva", "Thank You, thank You Lord"),
                    ("உம் இரக்கம் என்றும் உள்ளதே", "Um irakkam endrum ullathe", "Your mercy endures forever"),
                ],
            },
            {
                "id": "sec-002-b",
                "section_type": "bridge",
                "label": "B",
                "lines": [
                    ("உம்மை போல யாரும் இல்லை", "Ummai pola yaarum illai", "There is no one like You"),
                    ("துதிக்கும் பாத்திரர் நீரே", "Thuthikkum paaththirar neere", "You alone are worthy of praise"),
                ],
            },
        ],
    },
    {
        "id": "song-003",
        "title": "சமாதானத்தின் தேவன் (God of Peace - Demo)",
        "language": "ta",
        "alternate_titles": ["Samathanathin Devan", "God of Peace"],
        "keywords": "samathanam peace refuge devan",
        "default_arrangement": ["V1", "C"],
        "license_status": "church_owned",
        "source_attribution": "Synthetic PoC fixture for Sangeetham",
        "sections": [
            {
                "id": "sec-003-v1",
                "section_type": "verse",
                "label": "V1",
                "lines": [
                    ("என் அடைக்கலமான கன்மலையே", "En adaikkalamaana kanmalaiye", "My rock and my refuge"),
                    ("உம் நிழலில் நான் இளைப்பாறுவேன்", "Um nizhalil naan ilaippaaruven", "In Your shadow I find rest"),
                ],
            },
            {
                "id": "sec-003-c",
                "section_type": "chorus",
                "label": "C",
                "lines": [
                    ("சமாதானம் தரும் தேவனே", "Samathanam tharum Devane", "God who gives peace"),
                    ("ஆமென் ஆமென் என்று பாடுவேன்", "Amen amen endru paaduven", "Amen, amen I will sing"),
                ],
            },
        ],
    },
    {
        "id": "song-004",
        "title": "உம்மை அப்பானு கூப்பிடத்தான் ஆசை",
        "language": "ta",
        "alternate_titles": [
            "Ummai Appaannu Kooppidaathaan Aasai",
            "Ummai Appanu Koopidathan Aasai",
            "Appanu Koopidava",
        ],
        "keywords": "ummai appa amma koopidava sollanum karuvil tholil kanneerai vinnappathai irakkathai",
        "default_arrangement": ["P", "C", "V1", "C", "V2", "C"],
        "license_status": "unverified",
        "source_attribution": "User-provided song lyrics (verify licensing before public distribution)",
        "sections": [
            {
                "id": "sec-004-p",
                "section_type": "verse",
                "label": "P",
                "lines": [
                    ("உம்மை அப்பானு கூப்பிடத்தான் ஆசை", "Ummai appaannu kooppidaathaan aasai", None),
                    ("அப்பானு கூப்பிடவா", "Appaannu kooppidaavaa", None),
                    ("உம்மை அம்மானு கூப்பிடவும் ஆசை", "Ummai ammaannu kooppidaavum aasai", None),
                    ("அம்மானும் கூப்பிடவா (2)", "Ammaannum kooppidaavaa (2)", None),
                ],
            },
            {
                "id": "sec-004-c",
                "section_type": "chorus",
                "label": "C",
                "lines": [
                    ("உம்மை அப்பானு கூப்பிடவா", "Ummai appaannu kooppidaavaa", None),
                    ("உம்மை அம்மானும் கூப்பிடவா", "Ummai ammaannum kooppidaavaa", None),
                ],
            },
            {
                "id": "sec-004-v1",
                "section_type": "verse",
                "label": "V1",
                "lines": [
                    ("கருவில் என்னை காத்தத பார்த்தா", "Karuvil ennai kaaththatha paarththaa", None),
                    ("அம்மானு சொல்லனும்", "Ammaannu sollanum", None),
                    ("உம் தோளில் என்னை சுமப்பதை பார்த்தா", "Um tholil ennai sumappathai paarththaa", None),
                    ("அப்பானு சொல்லனும்", "Appaannu sollanum", None),
                    ("என்னை கெஞ்சுவதும் கொஞ்சுவதும் பார்த்தா", "Ennai kenjuvathum konjuvathum paarththaa", None),
                    ("அம்மானு சொல்லனும்", "Ammaannu sollanum", None),
                    ("என்னை ஆற்றுவதும் தேற்றுவதும் பார்த்தா", "Ennai aatruvathum thetruvathum paarththaa", None),
                    ("அப்பானு சொல்லனும் – உம்மை அப்பானு கூப்பிடவா…", "Appaannu sollanum – ummai appaannu kooppidaavaa…", None),
                ],
            },
            {
                "id": "sec-004-v2",
                "section_type": "verse",
                "label": "V2",
                "lines": [
                    ("என் கண்ணீரை துடைப்பதை பார்த்தா", "En kanneerai thudaippathai paarththaa", None),
                    ("அம்மானு சொல்லனும்", "Ammaannu sollanum", None),
                    ("என் விண்ணப்பத்தை கேட்பதை பார்த்தா", "En vinnappaththai ketpathai paarththaa", None),
                    ("அப்பானு சொல்லனும்", "Appaannu sollanum", None),
                    ("என்னை ஏந்துவதும் தாங்குவதும் பார்த்தா", "Ennai enthuvathum thaanguvathum paarththaa", None),
                    ("அம்மானு சொல்லனும்", "Ammaannu sollanum", None),
                    ("உம் இரக்கத்தை உருக்கத்தை பார்த்தா", "Um irakkaththai urukkaththai paarththaa", None),
                    ("அப்பானு சொல்லனும் – உம்மை அப்பானு கூப்பிடவா…", "Appaannu sollanum – ummai appaannu kooppidaavaa…", None),
                ],
            },
        ],
    },
    {
        "id": "song-005",
        "title": "நல்லவரே இயேசு தேவா",
        "language": "ta",
        "alternate_titles": ["Nallavare Yesu Deva", "Nallavare Yesuve"],
        "keywords": "nallavare yesu deva nanmaiyinal mudisooti kirubaigalai parisuththamaam thudhippen sthoththiram nandri",
        "default_arrangement": ["P", "V1", "V2", "V3"],
        "license_status": "unverified",
        "source_attribution": "User-provided song lyrics (verify licensing before public distribution)",
        "sections": [
            {
                "id": "sec-005-p",
                "section_type": "chorus",
                "label": "P",
                "lines": [
                    ("நல்லவரே இயேசு தேவா", "Nallavare Yesu Deva", None),
                    ("நன்மையினால் முடிசூட்டி", "Nanmaiyinaal mudisootti", None),
                    ("கிருபைகளை பொழிந்திவீர்", "Kirubaigalai pozhinthiveer", None),
                    ("என்றென்றுமாய் நடத்திடுவீர்", "Endrendrumaai nadaththiduveer", None),
                ],
            },
            {
                "id": "sec-005-v1",
                "section_type": "verse",
                "label": "V1",
                "lines": [
                    ("உம்முடைய பரிசுத்தமாம்", "Ummudaiya parisuththamaam", None),
                    ("வீட்டின் நன்மையால்", "Veettin nanmaiyaal", None),
                    ("திருப்தியாக்கியே நிதம் நடத்தினீரே", "Thirupthiyaakkiye nitham nadaththineere", None),
                    ("தேவா உம்மை நான் என்றும் துதிப்பேன்", "Deva ummai naan endrum thuthippen", None),
                ],
            },
            {
                "id": "sec-005-v2",
                "section_type": "verse",
                "label": "V2",
                "lines": [
                    ("தடுமாறும் வேளையிலும் சித்தம் செய்திட", "Thadumaarum velaiyilum siththam seythida", None),
                    ("பாதை காட்டினீரே என்றும் ஸ்தோத்திரம்", "Paathai kaattineere endrum sthoththiram", None),
                    ("தேவா உம்மை நான் என்றும் துதிப்பேன்", "Deva ummai naan endrum thuthippen", None),
                ],
            },
            {
                "id": "sec-005-v3",
                "section_type": "verse",
                "label": "V3",
                "lines": [
                    ("இதுவரையும் நடத்தி வந்த உமது நன்மையை", "Ithuvaraiyum nadaththi vantha umathu nanmaiyai", None),
                    ("என்றும் மறவேனே நன்றி இயேசுவே", "Endrum maravene nandri Yesuve", None),
                    ("தேவா உம்மை நான் என்றும் துதிப்பேன்.", "Deva ummai naan endrum thuthippen", None),
                ],
            },
        ],
    },
    {
        "id": "song-006",
        "title": "மாயையான இந்த உலகினிலே",
        "language": "ta",
        "alternate_titles": [
            "Maayaiyaana Intha Ulaginile",
            "Thenilum Inimaiyaanavare",
            "Neer Illaa Vaazhkkai",
        ],
        "keywords": "maayaiyaana ulaginile thenilum inimaiyaanavare paadalin raagam neer illaa vaazhkkai thanimaiyaana",
        "default_arrangement": ["V1", "C", "V2", "C", "B", "C", "C"],
        "license_status": "unverified",
        "source_attribution": "User-provided song lyrics (verify licensing before public distribution)",
        "sections": [
            {
                "id": "sec-006-v1",
                "section_type": "verse",
                "label": "V1",
                "lines": [
                    ("மாயையான இந்த உலகினிலே", "Maayaiyaana intha ulaginile", None),
                    ("பாவியான என்னை தேடிவந்தீரே", "Paaviyaana ennai thedivantheere", None),
                    ("நீர் இல்லா வாழ்க்கை இனி", "Neer illaa vaazhkkai ini", None),
                    ("வாழ்க்கையில்லை", "Vaazhkkaiyillai", None),
                    ("நிலையிலலாத இந்த உலகினிலே", "Nilaiyillaatha intha ulaginile", None),
                    ("கால்களை உறுதியாக்கிணீரரே", "Kaalgalai uruthiyaakkineere", None),
                    ("உம்மை விட்டு நானும் எங்கே செல்வேன்", "Ummai vittu naanum enge selven", None),
                    ("என் இயேசுவே", "En Yesuve", None),
                ],
            },
            {
                "id": "sec-006-c",
                "section_type": "chorus",
                "label": "C",
                "lines": [
                    ("தேனிலும் இனிமையானவரே", "Thenilum inimaiyaanavare", None),
                    ("பாடலின் ராகமுமானவரே", "Paadalin raagamumaanavare", None),
                    ("உம் நாமம் உயர வேண்டும்", "Um naamam uyara vendum", None),
                    ("பூவிலே மாந்தர் பாடவே", "Poovile maanthar paadave", None),
                ],
            },
            {
                "id": "sec-006-v2",
                "section_type": "verse",
                "label": "V2",
                "lines": [
                    ("தனிமையான இந்த வாழ்வினிலே", "Thanimaiyaana intha vaazhvinile", None),
                    ("மகிமையை தந்த மகத்துவரே", "Magimaiyai thantha magaththuvare", None),
                    ("நீர் இல்லா வாழ்க்கை இனி", "Neer illaa vaazhkkai ini", None),
                    ("வாழ்க்கை இல்லை", "Vaazhkkai illai", None),
                    ("தூய்மையாய் என்னை மாற்றுகிறீர்", "Thooymaiyaai ennai maatrugireer", None),
                    ("செமையான வழியில் நடத்துகிறீர்", "Semmaiyaana vazhiyil nadaththugireer", None),
                    ("உம்மை விட்டு நானும் எங்கே செல்வேன்", "Ummai vittu naanum enge selven", None),
                    ("என் இயேசுவே", "En Yesuve", None),
                ],
            },
            {
                "id": "sec-006-b",
                "section_type": "bridge",
                "label": "B",
                "lines": [
                    ("நீர் இல்லா வாழ்க்கை வாழ்க்கையில்லை", "Neer illaa vaazhkkai vaazhkkaiyillai", None),
                    ("அங்கும் இங்கும் அலைந்த போதும்", "Angum ingum alaintha pothum", None),
                    ("நிம்மதி இல்லை", "Nimmathi illai", None),
                    ("உம்மையே நானும் பற்றிடுவேனே", "Ummaiye naanum patriduvene", None),
                    ("இன்பத்திலும் துன்பத்திலும்", "Inbaththilum thunbaththilum", None),
                    ("நம்பிடுவேனே", "Nambiduvene", None),
                ],
            },
        ],
    },
]

SAMPLE_TRANSLATIONS = [
    {
        "id": "tr-kjv",
        "code": "KJV",
        "name": "King James Version (Public Domain)",
        "language": "en",
        "license_status": "public_domain",
    },
    {
        "id": "tr-ta-demo",
        "code": "TA_DEMO",
        "name": "Tamil Public-Domain Demo",
        "language": "ta",
        "license_status": "public_domain",
    },
]

SAMPLE_VERSES = [
    (
        "tr-kjv",
        19,
        "Psalms",
        ["Psalm", "Psa", "Sangeetham", "சங்கீதம்"],
        23,
        1,
        "The LORD is my shepherd; I shall not want.",
    ),
    (
        "tr-kjv",
        19,
        "Psalms",
        ["Psalm", "Psa", "Sangeetham", "சங்கீதம்"],
        23,
        2,
        "He maketh me to lie down in green pastures: he leadeth me beside the still waters.",
    ),
    (
        "tr-kjv",
        19,
        "Psalms",
        ["Psalm", "Psa", "Sangeetham", "சங்கீதம்"],
        23,
        3,
        "He restoreth my soul: he leadeth me in the paths of righteousness for his name's sake.",
    ),
    (
        "tr-kjv",
        43,
        "John",
        ["Jn", "Yohaan", "யோவான்"],
        3,
        16,
        "For God so loved the world, that he gave his only begotten Son, that whosoever believeth in him should not perish, but have everlasting life.",
    ),
    (
        "tr-kjv",
        19,
        "Psalms",
        ["Psalm", "Psa", "Sangeetham", "சங்கீதம்"],
        121,
        1,
        "I will lift up mine eyes unto the hills, from whence cometh my help.",
    ),
    (
        "tr-ta-demo",
        19,
        "சங்கீதம்",
        ["Psalms", "Psalm", "Psa", "Sangeetham"],
        23,
        1,
        "கர்த்தர் என் மேய்ப்பராயிருக்கிறார்; நான் தாழ்ச்சியடையேன்.",
    ),
    (
        "tr-ta-demo",
        19,
        "சங்கீதம்",
        ["Psalms", "Psalm", "Psa", "Sangeetham"],
        23,
        2,
        "அவர் என்னைப் புல்லுள்ள இடங்களில் மேய்த்து, அமர்ந்த தண்ணீர்கள் அண்டையில் என்னைக் கொண்டுபோய் விடுகிறார்.",
    ),
    (
        "tr-ta-demo",
        43,
        "யோவான்",
        ["John", "Jn", "Yohaan"],
        3,
        16,
        "தேவன், தம்முடைய ஒரேபேறான குமாரனை விசுவாசிக்கிறவன் எவனோ அவன் கெட்டுப்போகாமல் நித்தியஜீவனை அடையும்படிக்கு, அவரைத் தந்தருளி, இவ்வளவாய் உலகத்தில் அன்புகூர்ந்தார்.",
    ),
    (
        "tr-ta-demo",
        19,
        "சங்கீதம்",
        ["Psalms", "Psalm", "Psa", "Sangeetham"],
        121,
        1,
        "எனக்கு ஒத்தாசை வரும் பர்வதங்களுக்கு நேராக என் கண்களை ஏறெடுக்கிறேன்.",
    ),
]


def _upsert_song(conn: sqlite3.Connection, song: dict) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO songs (
            id, title, title_normalized, language, alternate_titles,
            keywords_normalized, default_arrangement, license_status, source_attribution
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            song["id"],
            song["title"],
            normalize_key(song["title"]),
            song["language"],
            json.dumps(song["alternate_titles"], ensure_ascii=False),
            normalize_key(song["keywords"] + " " + " ".join(song["alternate_titles"])),
            json.dumps(song["default_arrangement"]),
            song["license_status"],
            song["source_attribution"],
        ),
    )

    for s_idx, sec in enumerate(song["sections"]):
        conn.execute(
            """
            INSERT OR IGNORE INTO song_sections (id, song_id, section_type, label, sort_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            (sec["id"], song["id"], sec["section_type"], sec["label"], s_idx),
        )
        for l_idx, (ta, tg, en) in enumerate(sec["lines"]):
            norm_src = " ".join(filter(None, [ta, tg, en]))
            conn.execute(
                """
                INSERT OR IGNORE INTO song_lines (id, section_id, line_order, text_tamil, text_tanglish, text_english, normalized_key)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"{sec['id']}-l{l_idx}",
                    sec["id"],
                    l_idx,
                    ta,
                    tg,
                    en,
                    normalize_key(norm_src),
                ),
            )


def seed_database(conn: sqlite3.Connection, force_demo: bool = False) -> None:
    import os

    if not force_demo and os.environ.get("SANGEETHAM_SEED_DEMO", "").strip().lower() not in ("1", "true", "yes"):
        # Ensure an active service row exists in production without injecting demo songs/verses.
        svc_existing = conn.execute("SELECT COUNT(*) AS cnt FROM services").fetchone()["cnt"]
        if svc_existing == 0:
            conn.execute(
                """
                INSERT INTO services (id, name, service_date, status)
                VALUES ('svc-default', 'Sunday Service', ?, 'active')
                """,
                (date.today().isoformat(),),
            )
            conn.commit()
        return

    for song in SAMPLE_SONGS:
        _upsert_song(conn, song)

    tr_existing = conn.execute("SELECT COUNT(*) AS cnt FROM bible_translations").fetchone()["cnt"]
    if tr_existing == 0:
        for tr in SAMPLE_TRANSLATIONS:
            conn.execute(
                """
                INSERT INTO bible_translations (id, code, name, language, license_status)
                VALUES (?, ?, ?, ?, ?)
                """,
                (tr["id"], tr["code"], tr["name"], tr["language"], tr["license_status"]),
            )
        for tr_id, book_num, book_name, alts, ch, vs, text in SAMPLE_VERSES:
            conn.execute(
                """
                INSERT INTO bible_verses (
                    id, translation_id, book_number, book_name, book_name_alt,
                    chapter, verse, text, normalized_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    tr_id,
                    book_num,
                    book_name,
                    json.dumps(alts, ensure_ascii=False),
                    ch,
                    vs,
                    text,
                    normalize_key(text),
                ),
            )

    svc_id = "svc-default"
    svc_existing = conn.execute("SELECT COUNT(*) AS cnt FROM services").fetchone()["cnt"]
    if svc_existing == 0:
        conn.execute(
            """
            INSERT INTO services (id, name, service_date, status)
            VALUES (?, ?, ?, 'active')
            """,
            (svc_id, "Sunday Service (Demo)", date.today().isoformat()),
        )
        v_row = conn.execute(
            """
            SELECT id FROM bible_verses
            WHERE translation_id = 'tr-ta-demo' AND book_number = 19 AND chapter = 23 AND verse = 1
            """
        ).fetchone()
        if v_row:
            conn.execute(
                """
                INSERT OR IGNORE INTO standby_history (
                    id, service_id, bible_verse_id, book_number, chapter, verse,
                    translation_code, status, display_order
                ) VALUES (?, ?, ?, 19, 23, 1, 'TA_DEMO', 'confirmed', 0)
                """,
                (str(uuid.uuid4()), svc_id, v_row["id"]),
            )

    active_svc = conn.execute(
        "SELECT id FROM services WHERE status = 'active' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if active_svc:
        for idx, song in enumerate(SAMPLE_SONGS):
            conn.execute(
                """
                INSERT OR IGNORE INTO service_playlist_items (id, service_id, song_id, sort_order)
                VALUES (?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), active_svc["id"], song["id"], idx),
            )

    conn.commit()
    rebuild_song_fts_index(conn)
