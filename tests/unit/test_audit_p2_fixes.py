"""Regression tests for P2 reliability audit fixes."""
from __future__ import annotations

import os
import sqlite3
from unittest.mock import MagicMock, patch

import pytest

from core import link_manager as lm
from integrations.audio import AnkiTTSFiller
from speaking.service import SpeakingService
from speaking.store import SpeakingStore


def test_p2_12_sqlite_connections_close_on_context_exit(tmp_path, monkeypatch):
    db_file = tmp_path / "links.db"
    monkeypatch.setattr(lm, "DB_PATH", str(db_file))
    with lm.get_db_connection() as conn:
        conn.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")

    store = SpeakingStore(db_path=tmp_path / "speaking.db")
    with store._connect() as sconn:
        sconn.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        sconn.execute("SELECT 1")


def test_p2_13_generate_gtts_cleans_up_temp_file_on_store_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("integrations.audio.TEMP_DIR", str(tmp_path))

    class FakeTTS:
        def __init__(self, *args, **kwargs):
            pass

        def save(self, path):
            with open(path, "wb") as f:
                f.write(b"mp3")

    with patch("integrations.audio.gTTS", FakeTTS), patch(
        "integrations.audio.AnkiConnector.invoke", side_effect=RuntimeError("upload failed")
    ):
        tag, method = AnkiTTSFiller.generate_gtts("hello")

    assert tag == ""
    assert method == "Error"
    assert list(tmp_path.iterdir()) == []


def test_p2_13_run_audio_addition_queries_only_empty_audio():
    captured = {}

    def fake_find_notes(query):
        captured["query"] = query
        return []

    with patch("integrations.audio.AnkiConnector.find_notes", side_effect=fake_find_notes):
        assert AnkiTTSFiller.run_audio_addition() is True
    assert '"소리:"' in captured["query"]


def test_p2_14_register_attempt_candidates_notifies_once(tmp_path):
    store = SpeakingStore(db_path=tmp_path / "speaking.db")
    notify_calls = []
    svc = SpeakingService(store=store, on_anki_changed=lambda: notify_calls.append(1))

    store.list_candidates_for_attempt = MagicMock(
        return_value=[{"id": 1, "added_note_id": None}, {"id": 2, "added_note_id": None}]
    )
    svc.register_candidate = MagicMock(return_value={"success": True, "duplicate": False})

    res = svc.register_attempt_candidates(attempt_id=99)
    assert res["added"] == 2
    assert len(notify_calls) == 1
    for call in svc.register_candidate.call_args_list:
        assert call.kwargs.get("notify") is False
