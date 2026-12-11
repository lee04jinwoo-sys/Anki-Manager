"""Regression tests for live sentence-vocab fallback and nightly en/zh relink."""
from __future__ import annotations

from core import link_manager as lm
from core.link_manager import LinkManager
from integrations import nightly_maintenance as nm


def test_get_linked_vocab_for_sentence_falls_back_to_vocab_cache_when_links_empty(tmp_path, monkeypatch):
    db_file = tmp_path / "links.db"
    monkeypatch.setattr(lm, "DB_PATH", str(db_file))
    lm.init_db()
    with lm.get_db_connection() as conn:
        conn.execute(
            "INSERT INTO vocab_cache (note_id, word, meaning, pos, link_count, lang) VALUES (?, ?, ?, ?, ?, ?)",
            (1796786565091, "fall out with A", "A와 사이가 틀어지다", "idiom", 0, "en"),
        )
        conn.execute(
            "INSERT INTO vocab_cache (note_id, word, meaning, pos, link_count, lang) VALUES (?, ?, ?, ?, ?, ?)",
            (1796786565092, "take a break", "휴식을 취하다", "idiom", 0, "en"),
        )
        conn.commit()

    # links 테이블이 비어 있어도 vocab_cache 실시간 폴백으로 fall out with A를 찾아야 한다
    items = LinkManager.get_linked_vocab_for_sentence(
        "They fell out with each other over money.", lang="en"
    )
    assert any(i["word"] == "fall out with A" and i["meaning"] == "A와 사이가 틀어지다" for i in items)
    assert all(i["word"] != "take a break" for i in items)


def test_nightly_relink_all_scans_both_en_and_zh():
    scanned = []
    sent = []

    def fake_scan(lang):
        scanned.append(lang)
        return {"data": {"total_links": 10}}

    nm.relink_all(scan=fake_scan, send=sent.append)
    assert scanned == ["en", "zh"]
    assert sent == []
