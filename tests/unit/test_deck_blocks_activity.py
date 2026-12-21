"""anki_addon/deck_blocks/activity.py — 복습 기록으로 잔디 패널을 그리는 순수 함수 테스트."""
import importlib.util
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "deck_blocks_activity", ROOT / "anki_addon" / "deck_blocks" / "activity.py"
)
activity = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(activity)

TODAY = date(2026, 12, 21)  # 월요일


def cells(html):
    return re.findall(r'<i class="([^"]*)" title="([^"]*)"></i>', html)


def test_current_streak_counts_back_from_today():
    assert activity.streaks({0: 5, 1: 3, 2: 1, 4: 9}) == (3, 3)


def test_streak_survives_until_today_is_over():
    # 오늘 아직 안 했어도 어제까지 이어졌으면 끊긴 게 아니다
    assert activity.streaks({1: 3, 2: 1}) == (2, 2)
    assert activity.streaks({2: 3, 3: 1}) == (0, 2)


def test_longest_streak_uses_full_history():
    assert activity.streaks({0: 1, 500: 1, 501: 1, 502: 1}) == (1, 3)
    assert activity.streaks({}) == (0, 0)


def test_grid_covers_53_weeks_and_ends_today():
    got = cells(activity.render_activity({0: 7}, TODAY, 4, ""))
    # 일요일 시작 53주: 지난 52주 + 이번 주 일·월
    assert len(got) == 52 * 7 + 2
    assert got[-1] == ("l4 today", "Dec 21, 2026: 7 reviews")
    assert got[0][1].startswith("Dec 21, 2025")


def test_levels_are_quartiles_and_empty_days_are_level_zero():
    counts = {i: n for i, n in enumerate([10, 20, 30, 40, 50, 60, 70, 80])}
    got = [c.split()[0] for c, _ in cells(activity.render_activity(counts, TODAY, 0, ""))][-9:]
    assert got == ["l0", "l4", "l4", "l3", "l3", "l2", "l2", "l1", "l1"]


def test_singular_and_empty_day_tooltips():
    got = cells(activity.render_activity({0: 1}, TODAY, 0, ""))
    assert got[-1][1].endswith(": 1 review")
    assert got[-2][1].endswith(": no reviews")


def test_panel_uses_tile_palette_and_keeps_anki_stats_line():
    line = "<div id='studiedToday'>Studied 393 cards</div>"
    html = activity.render_activity({0: 393, 1: 1200}, TODAY, 4, line)
    assert 'class="db-panel c4"' in html
    assert line in html
    assert '<div class="db-total">2</div>' in html
    assert "796" in html  # 공부한 날 평균 (1593 / 2)


def test_month_labels_do_not_overlap():
    html = activity.render_activity({0: 1}, TODAY, 0, "")
    cols = [int(c) for c in re.findall(r'grid-column:(\d+)', html)]
    assert len(cols) >= 11 and cols[-1] <= 52
    assert all(b - a >= 3 for a, b in zip(cols, cols[1:]))


def test_no_history_still_renders():
    html = activity.render_activity({}, TODAY, 0, "")
    assert '<div class="db-total">0</div>' in html
    assert {c.split()[0] for c, _ in cells(html)} == {"l0"}
