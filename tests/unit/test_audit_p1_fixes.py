"""Regression tests for P1 backend audit fixes (TDD)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

import config
from backend.schemas.cards import SentenceBulkCreateRequest, SentenceItem, VocabBulkCreateRequest, VocabItem
from backend.services import card_service, leech_history, stats_service
from core import link_manager as lm
from core.completer import NoteCompleter
from core.link_manager import LinkManager
from integrations import speaking_bot


def test_p1_3_chinese_deck_names_match_stats_service():
    assert config.DECK_ZH_VOCAB == stats_service.CHINESE_DECKS[0][0]
    assert config.DECK_ZH_SENTENCE == stats_service.CHINESE_DECKS[1][0]
    assert config.DECK_ZH_VOCAB == "1. Language::1.2. Chinese::Vocabulary"
    assert config.DECK_ZH_SENTENCE == "1. Language::1.2. Chinese::Sentence"


def test_p1_4_speaking_bot_debrief_sets_force_debrief_for_next_voice():
    sent = []
    calls = []

    def fake_backend(method, path, payload):
        calls.append((method, path, payload))
        return {"message": "debrief ok"}

    def fake_send(chat_id, text, reply_markup=None):
        sent.append((chat_id, text))

    def fake_download(file_id):
        return b"oggdata", "debrief.ogg"

    speaking_bot.process_updates(
        [
            {"update_id": 1, "message": {"chat": {"id": 42}, "text": "/debrief"}},
            {"update_id": 2, "message": {"chat": {"id": 42}, "voice": {"file_id": "f1"}}},
            {"update_id": 3, "message": {"chat": {"id": 42}, "voice": {"file_id": "f2"}}},
        ],
        allowed_chat_id=42,
        backend=fake_backend,
        send=fake_send,
        download_file=fake_download,
    )

    assert len(calls) == 2
    assert calls[0][1] == "/api/speaking/voice"
    assert calls[0][2].get("force_debrief") is True
    assert not calls[1][2].get("force_debrief")


def test_p1_5_get_vocab_list_leech_propagates_anki_error():
    LinkManager.invalidate_leech_cache()
    with patch("core.link_manager.AnkiConnector.invoke", side_effect=RuntimeError("AnkiConnect down")):
        with pytest.raises(RuntimeError, match="AnkiConnect down"):
            LinkManager.get_vocab_list(filter_mode="leech", lang="en")


def test_p1_6_bulk_create_reports_failure_when_chunk_raises():
    with patch("backend.services.card_service.add_notes_skipping_failures", side_effect=RuntimeError("boom")):
        s_res = card_service.create_bulk_sentences(
            SentenceBulkCreateRequest(items=[SentenceItem(sentence="Hello world.", translation="안녕")])
        )
        v_res = card_service.create_bulk_vocabs(
            VocabBulkCreateRequest(items=[VocabItem(word="hello", meaning="안녕")])
        )
    assert s_res.success is False
    assert s_res.error and "boom" in s_res.error
    assert v_res.success is False
    assert v_res.error and "boom" in v_res.error


def test_p1_7_completer_chinese_single_fallback_uses_zh_system_prompt():
    captured = {}

    def fake_generate_json(sys_inst, prompt, temp):
        captured["sys_inst"] = sys_inst
        captured["prompt"] = prompt
        return {"뜻": "안녕"}, "mock"

    completer = NoteCompleter(use_router=True)
    with patch("core.completer.generate_json", side_effect=fake_generate_json):
        res = completer.complete_fields("Chinese Sentence", "你好", {"문장": "你好"}, ["뜻"])

    assert res == {"뜻": "안녕"}
    assert captured["sys_inst"] == config.NOTE_COMPLETOR_ZH_SYS_INSTRUCT


def test_p1_8_index_single_vocab_replaces_stale_links(tmp_path, monkeypatch):
    db_file = tmp_path / "links.db"
    monkeypatch.setattr(lm, "DB_PATH", str(db_file))
    lm.init_db()
    with lm.get_db_connection() as conn:
        conn.execute(
            "INSERT INTO links (vocab_note_id, vocab_word, sentence_note_id, sentence_text, lang) VALUES (?, ?, ?, ?, ?)",
            (101, "oldword", 201, "This has oldword inside.", "en"),
        )
        conn.execute(
            "INSERT INTO links (vocab_note_id, vocab_word, sentence_note_id, sentence_text, lang) VALUES (?, ?, ?, ?, ?)",
            (102, "other", 202, "We take a leap of faith today.", "en"),
        )
        conn.commit()

    LinkManager.index_single_vocab(101, "take a leap of faith", "믿음의 도약을 하다", "idiom", lang="en")

    with lm.get_db_connection() as conn:
        rows = conn.execute("SELECT vocab_word, sentence_note_id FROM links WHERE vocab_note_id = 101").fetchall()
        vc = conn.execute("SELECT word, link_count FROM vocab_cache WHERE note_id = 101").fetchone()
    assert [(r["vocab_word"], r["sentence_note_id"]) for r in rows] == [("take a leap of faith", 202)]
    assert vc["word"] == "take a leap of faith"
    assert vc["link_count"] == 1


def test_p1_9_treated_list_filters_by_lang(tmp_path, monkeypatch):
    monkeypatch.setattr(leech_history, "DB_PATH", tmp_path / "leech.db")
    monkeypatch.setattr(lm, "DB_PATH", str(tmp_path / "links.db"))
    lm.init_db()

    leech_history.record([{"note_id": 1, "word": "apple", "action": "reset", "lapses_at": 5, "lang": "en"}])
    leech_history.record([{"note_id": 2, "word": "苹果", "action": "reset", "lapses_at": 5, "lang": "zh"}])

    with patch("core.link_manager.AnkiConnector.invoke", return_value=[]):
        en_res = LinkManager._treated_list(25, 0, None, lang="en")
        zh_res = LinkManager._treated_list(25, 0, None, lang="zh")

    assert [i["note_id"] for i in en_res["items"]] == [1]
    assert [i["note_id"] for i in zh_res["items"]] == [2]
