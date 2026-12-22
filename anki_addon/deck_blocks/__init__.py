"""Deck Blocks — Anki 메인 화면(덱 목록)을 2열 큰 블록으로 바꾸는 데스크톱 애드온.

화면만 바꾼다. 카드·복습 데이터는 건드리지 않는다.
렌더링 중 오류가 나면 Anki 기본 목록을 그대로 보여준다.
"""
from datetime import date

from aqt import gui_hooks, mw

from .activity import render_activity
from .render import chrome_head, free_color, render_tree


def _hidden_ids() -> set[int]:
    # Anki 기본 동작과 같게: 카드도 하위 덱도 없는 Default 덱은 숨긴다
    try:
        if mw.col.db.scalar("select 1 from cards where did = 1 or odid = 1 limit 1"):
            return set()
        return {1}
    except Exception:
        return set()


def _review_counts() -> tuple[dict[int, int], date]:
    """{며칠 전: 복습 횟수}와 오늘 날짜. 하루의 경계는 Anki 설정을 따른다."""
    cutoff = mw.col.sched.day_cutoff  # 다음 날이 시작되는 시각
    rows = mw.col.db.all(
        "select cast((? - id) / 86400000 as int), count() from revlog"
        " where ease > 0 and id < ? group by 1",  # ease 0은 수동 일정 변경
        cutoff * 1000 - 1, cutoff * 1000,
    )
    return {d: n for d, n in rows}, date.fromtimestamp(cutoff - 86400)


def _tile_colors() -> dict[str, str]:
    # 애드온 설정(config.json)의 "tile_colors": 덱 이름 → 색 이름
    try:
        return dict((mw.addonManager.getConfig(__name__) or {}).get("tile_colors") or {})
    except Exception:
        return {}


def _on_render(deck_browser, content) -> None:
    try:
        tree = mw.col.sched.deck_due_tree()
        hidden = _hidden_ids()
        colors = _tile_colors()
        new_tree = render_tree(
            tree,
            current_id=mw.col.decks.get_current_id(),
            hidden_ids=hidden,
            colors=colors,
        )
        counts, today = _review_counts()
        new_stats = render_activity(
            counts, today, color=free_color(tree, hidden, colors), stats=content.stats
        )
        content.tree, content.stats = new_tree, new_stats
    except Exception as e:  # 기본 화면으로 둔다
        print(f"[deck_blocks] render failed, using default: {e!r}")


def _on_web_content(web_content, context) -> None:
    try:
        web_content.head += chrome_head(type(context).__name__)
    except Exception as e:  # 기본 메뉴로 둔다
        print(f"[deck_blocks] menu style failed, using default: {e!r}")


gui_hooks.webview_will_set_content.append(_on_web_content)
gui_hooks.deck_browser_will_render_content.append(_on_render)
