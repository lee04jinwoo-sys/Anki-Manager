"""Test-First TDD suite for the Basic-Word Phrasal/Idiom Dark Matter Scanner.

Covers:
1. Expression normalization & possessive/tense/separable-phrasal matching
2. PatternMatcher integration (fixing STATUS.md possessive/irregular link bug)
3. Constituent-word rank <= 2500 filtering (including hyphens & slots)
4. Read-only Anki coverage (Vocabulary headword, Vocabulary examples, Sentence/Grammar)
5. Strict read-only AnkiConnect invariant & JSON/Markdown report generation
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from core import link_manager
from core.dark_matter_scanner import (
    DarkMatterScanner,
    AnkiReadOnlyClient,
    evaluate_constituent_ranks,
    render_markdown_report,
)
from core.expression_matcher import (
    build_expression_regex,
    canonical_phrase_key,
    expand_slash_variants,
    extract_index_keywords,
    normalize_text,
    phrase_matches_text,
)
from core.link_manager import LinkManager, PatternMatcher, get_db_connection
from integrations.anki_connect import AnkiConnector


# ---------------------------------------------------------------------------
# 1. Expression normalization & possessive/tense/separable matching
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("expression", "sentence"),
    [
        ("lose one's cool", "He lost his cool during the meeting."),
        ("lose one's cool", "Don't lose your cool over a small mistake."),
        ("lose one's cool", "She was losing her cool in front of everyone."),
        ("lose one's cool", "John lost John's cool after the call."),
        ("make up one's mind", "They finally made up their minds."),
        ("make up one's mind", "He has made up his mind to leave."),
        ("to A's delight", "To his delight, the experiment succeeded."),
        ("to A's delight", "To Sarah's delight, the package arrived early."),
        ("get A out of one's system", "I finally got it out of my system."),
        ("keep one's fingers crossed", "She kept her fingers crossed all night."),
        ("take off one's glasses", "She took off her glasses and sighed."),
        ("put off", "They put it off until Monday."),
        ("put off", "We kept putting off the meeting."),
        ("put A off", "I kept putting off the meeting."),
        ("put A off", "She put the decision off for a week."),
        ("turn down", "He turned my offer down immediately."),
        ("turn down", "She turned down the job."),
        ("break down", "My car broke down on the highway."),
        ("figure out", "We need to figure this out together."),
        ("get / give the low-down", "She gave me the low-down on the project."),
        ("a dry run / dummy run", "Let's do a dry run before the launch."),
    ],
)
def test_expression_matches_inflected_and_possessive_sentences(expression: str, sentence: str):
    assert phrase_matches_text(expression, sentence), f"{expression!r} should match {sentence!r}"


@pytest.mark.parametrize(
    ("expression", "sentence"),
    [
        ("put off", "He put the book on the table and walked off."),
        ("break down", "Take a break and sit down over there."),
        ("lose one's cool", "That is a very cool jacket he lost yesterday."),
        ("bear with", "I saw a bear in the woods with my friends."),
    ],
)
def test_expression_does_not_false_match_unrelated_sentences(expression: str, sentence: str):
    assert not phrase_matches_text(expression, sentence), f"{expression!r} must not match {sentence!r}"


def test_canonical_phrase_key_unifies_slots_entities_and_possessives():
    assert canonical_phrase_key("lose one's cool") == canonical_phrase_key("lose one&#x27;s cool")
    assert canonical_phrase_key("lose one's cool") == canonical_phrase_key("lose A's cool")
    assert canonical_phrase_key("lose one's cool") == canonical_phrase_key("lose your cool")
    assert canonical_phrase_key("put off") == canonical_phrase_key("put A off")
    assert canonical_phrase_key("put off") == canonical_phrase_key("put off A")
    assert canonical_phrase_key("bear with somebody") == canonical_phrase_key("bear with A")
    assert canonical_phrase_key("bear with somebody") == canonical_phrase_key("bear with")
    assert canonical_phrase_key("come down with&nbsp;") == canonical_phrase_key("come down with")


def test_expand_slash_variants():
    assert set(expand_slash_variants("get / give the low-down")) == {
        "get the low-down",
        "give the low-down",
    }
    assert set(expand_slash_variants("a fast / quick buck")) == {
        "a fast buck",
        "a quick buck",
    }


def test_normalize_text_cleans_html_and_smart_quotes():
    assert normalize_text("lose one&#x27;s cool&nbsp;") == "lose one's cool"
    assert normalize_text("figure out one\u2019s travel budget") == "figure out one's travel budget"


# ---------------------------------------------------------------------------
# 2. PatternMatcher integration with LinkManager
# ---------------------------------------------------------------------------


def test_pattern_matcher_handles_possessives_and_irregular_verbs():
    rx = PatternMatcher.build_regex("lose one's cool")
    assert rx is not None
    assert rx.search("He lost his cool during the meeting.")
    assert "one" not in PatternMatcher.get_index_keywords("lose one's cool")
    assert "los" not in PatternMatcher.get_index_keywords("lose one's cool")

    rx2 = PatternMatcher.build_regex("to A's delight")
    assert rx2 is not None
    assert rx2.search("To her delight, she passed.")
    assert "a's" not in PatternMatcher.get_index_keywords("to A's delight")


def test_link_manager_scan_links_possessive_and_irregular_sentences(monkeypatch, tmp_path):
    monkeypatch.setattr(link_manager, "DB_PATH", tmp_path / "links.db")
    vocab = {
        1: "lose one's cool",
        2: "to A's delight",
        3: "take off one's glasses",
    }
    sentences = {
        101: "He lost his cool during the meeting.",
        102: "To her delight, the test passed.",
        103: "She took off her glasses before reading.",
        104: "Completely unrelated text.",
    }

    def find_notes(cls, q):
        return list(vocab) if "Vocabulary" in q else list(sentences)

    def notes_info(cls, ids):
        out = []
        for i in ids:
            if i in vocab:
                out.append({"noteId": i, "fields": {"단어": {"value": vocab[i]}, "뜻": {"value": ""}, "품사": {"value": "idiom"}}})
            else:
                out.append({"noteId": i, "fields": {"문장": {"value": sentences[i]}}})
        return out

    monkeypatch.setattr(AnkiConnector, "find_notes", classmethod(find_notes))
    monkeypatch.setattr(AnkiConnector, "get_notes_info", classmethod(notes_info))
    LinkManager.scan_and_rebuild_links()

    with get_db_connection() as conn:
        pairs = {(r[0], r[1]) for r in conn.execute("SELECT vocab_note_id, sentence_note_id FROM links")}
    assert (1, 101) in pairs
    assert (2, 102) in pairs
    assert (3, 103) in pairs
    assert not any(s == 104 for _, s in pairs)


# ---------------------------------------------------------------------------
# 3. Constituent word rank <= 2500 evaluation (hyphens, slots, lemmatization)
# ---------------------------------------------------------------------------


def test_evaluate_constituent_ranks_handles_hyphens_slots_and_thresholds():
    rank_map = {
        "double": 1046,
        "cross": 1083,
        "flat": 1766,
        "out": 60,
        "lose": 1500,
        "cool": 1200,
        "backlog": 25419,
        "of": 2,
        "work": 125,
        "a": 5,
        "for": 7,
        "effort": 1992,
        "put": 200,
        "off": 225,
    }

    # Hyphenated words split cleanly instead of returning 999999
    r1 = evaluate_constituent_ranks("double-cross", rank_map, max_rank=2500)
    assert r1.passed is True
    assert r1.max_rank == 1083
    assert r1.token_ranks == {"double": 1046, "cross": 1083}

    # Possessive slot ignored in rank check
    r2 = evaluate_constituent_ranks("lose one's cool", rank_map, max_rank=2500)
    assert r2.passed is True
    assert r2.max_rank == 1500

    # Rare constituent fails
    r3 = evaluate_constituent_ranks("a backlog of work", rank_map, max_rank=2500)
    assert r3.passed is False
    assert r3.max_rank == 25419

    # Single word rejected (not a multi-word combination)
    r4 = evaluate_constituent_ranks("cool", rank_map, max_rank=2500)
    assert r4.passed is False

    # Literal grade 'A for effort' retains 'a' (rank 5) and passes
    r5 = evaluate_constituent_ranks("A for effort", rank_map, max_rank=2500)
    assert r5.passed is True
    assert r5.max_rank == 1992


# ---------------------------------------------------------------------------
# 4. DarkMatterScanner end-to-end coverage, ranking, and read-only guard
# ---------------------------------------------------------------------------


def _build_test_dbs(tmp_path: Path) -> tuple[Path, Path, Path]:
    freq_db = tmp_path / "frequency_corpus.db"
    with sqlite3.connect(freq_db) as con:
        con.execute("CREATE TABLE words (word TEXT PRIMARY KEY, count INTEGER NOT NULL, rank INTEGER NOT NULL)")
        words = [
            ("the", 100000, 1), ("of", 90000, 2), ("a", 80000, 5), ("for", 70000, 7),
            ("in", 60000, 6), ("on", 50000, 9), ("with", 40000, 13), ("up", 30000, 54),
            ("out", 28000, 60), ("get", 25000, 77), ("work", 20000, 125), ("make", 18000, 132),
            ("put", 15000, 200), ("off", 14000, 225), ("big", 12000, 330), ("take", 11000, 180),
            ("ask", 10000, 749), ("cool", 9000, 1200), ("break", 8500, 1618), ("down", 8400, 311),
            ("lose", 8000, 1500), ("mind", 7800, 900), ("bear", 5000, 2490), ("call", 9500, 400),
            ("day", 9600, 113), ("it", 9700, 11), ("figure", 7000, 1400), ("backlog", 100, 25419),
            ("system", 8200, 260), ("bad", 7500, 841), ("turn", 7400, 800), ("show", 7300, 500),
        ]
        con.executemany("INSERT INTO words VALUES (?, ?, ?)", words)

    idioms_db = tmp_path / "idioms_pool.db"
    with sqlite3.connect(idioms_db) as con:
        con.execute(
            """CREATE TABLE idioms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phrase TEXT UNIQUE NOT NULL,
                clean_phrase TEXT NOT NULL,
                definition_en TEXT,
                example_en TEXT,
                rank INTEGER,
                tier TEXT,
                word_count INTEGER,
                status TEXT DEFAULT 'candidate',
                filter_reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                meaning_ko TEXT
            )"""
        )
        rows = [
            # Covered in Vocabulary headword (HTML entity)
            ("lose one's cool", "lose one's cool", "get angry", "He lost his cool.", 1500, "freq::tier1_essential", 3, "candidate", None, None),
            # Covered in Sentence (inflected + possessive)
            ("make up one's mind", "make up one's mind", "decide", "Make up your mind.", 900, "freq::tier1_essential", 4, "candidate", None, None),
            # Covered ONLY in Vocabulary.예문 -> user requested treating vocab example as COVERED
            ("get A out of one's system", "get A out of one's system", "release urge", "Get it out of your system.", 260, "freq::tier1_essential", 6, "candidate", None, None),
            # Missing dark matter gap (rank <= 2500, appears in Modern Family)
            ("a big ask", "a big ask", "difficult request", "That is a big ask.", 749, "freq::tier1_essential", 3, "candidate", None, None),
            # Missing dark matter gap (rank <= 2500, not in Modern Family)
            ("bear with somebody", "bear with somebody", "be patient with", "Bear with me.", 2490, "freq::tier1_essential", 3, "candidate", None, None),
            # Filtered out: constituent rank > 2500
            ("a backlog of work", "a backlog of work", "uncompleted work", "", 25419, "freq::tier4_academic", 4, "candidate", None, None),
            # Filtered out: already imported
            ("call it a day", "call it a day", "stop working", "", 400, "freq::tier1_essential", 4, "imported", None, None),
        ]
        con.executemany(
            "INSERT INTO idioms (phrase, clean_phrase, definition_en, example_en, rank, tier, word_count, status, filter_reason, meaning_ko) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )

    mf_json = tmp_path / "modern_family_s1.json"
    mf_data = {
        "1": {
            "1": [
                "I know that is a big ask, Claire.",
                "Our car broke down on the way to the mall.",
                "Can you break down the numbers for me?",
                "Wait, did you turn down the offer?",
            ]
        }
    }
    mf_json.write_text(json.dumps(mf_data), encoding="utf-8")
    return freq_db, idioms_db, mf_json


def test_scanner_detects_gaps_respects_vocab_examples_as_covered_and_ranks_by_mf(tmp_path):
    freq_db, idioms_db, mf_json = _build_test_dbs(tmp_path)

    vocab_notes = [
        {"noteId": 1, "fields": {"단어": {"value": "lose one&#x27;s cool"}, "예문": {"value": "Don't lose your cool."}}},
        {"noteId": 2, "fields": {"단어": {"value": "system"}, "예문": {"value": "I finally got it out of my system. ||| The system works."}}},
        {"noteId": 3, "fields": {"단어": {"value": "turn down A"}, "예문": {"value": "She turned down the job."}}},
    ]
    sentence_notes = [
        {"noteId": 101, "fields": {"문장": {"value": "They made up their minds yesterday."}}},
    ]

    scanner = DarkMatterScanner(
        freq_db_path=freq_db,
        idioms_db_path=idioms_db,
        modern_family_path=mf_json,
        max_rank=2500,
        wordnet_verbs=["break down", "turn down"],
    )
    report = scanner.scan(vocab_notes=vocab_notes, sentence_notes=sentence_notes)

    gap_phrases = [g["phrase"] for g in report["gaps"]]
    # Already covered in vocab headword / sentence / vocab example must NOT be flagged as missing
    assert "lose one's cool" not in gap_phrases
    assert "make up one's mind" not in gap_phrases
    assert "get A out of one's system" not in gap_phrases
    assert "turn down" not in gap_phrases
    # Out-of-scope items must NOT appear
    assert "a backlog of work" not in gap_phrases
    assert "call it a day" not in gap_phrases

    # True dark matter gaps MUST appear
    assert "a big ask" in gap_phrases
    assert "break down" in gap_phrases
    assert "bear with somebody" in gap_phrases

    # Modern Family hit items rank ahead of zero-hit items
    by_phrase = {g["phrase"]: g for g in report["gaps"]}
    assert by_phrase["break down"]["modern_family_hits"] >= 2
    assert by_phrase["a big ask"]["modern_family_hits"] == 1
    assert by_phrase["bear with somebody"]["modern_family_hits"] == 0
    assert gap_phrases.index("break down") < gap_phrases.index("bear with somebody")
    assert gap_phrases.index("a big ask") < gap_phrases.index("bear with somebody")

    # Coverage breakdown records vocab_example explicitly
    assert report["summary"]["covered_by_vocab_example"] >= 1
    assert report["summary"]["covered_by_vocab_word"] >= 2
    assert report["summary"]["covered_by_sentence"] >= 1

    # Markdown report renders cleanly
    md = render_markdown_report(report)
    assert "break down" in md
    assert "a big ask" in md
    assert "bear with somebody" in md


def test_readonly_anki_client_blocks_write_actions():
    client = AnkiReadOnlyClient(url="http://127.0.0.1:18765")
    for forbidden in ("addNote", "addNotes", "updateNoteFields", "addTags", "deleteNotes", "sync"):
        with pytest.raises(PermissionError, match="Read-only"):
            client.invoke(forbidden)
