"""Deck Blocks — Anki 메인 화면(덱 목록)을 2열 큰 블록으로 바꾸는 데스크톱 애드온.

화면만 바꾼다. 카드·복습 데이터는 건드리지 않는다.
렌더링 중 오류가 나면 Anki 기본 목록을 그대로 보여준다.
"""
from aqt import gui_hooks, mw

from .render import chrome_head, render_tree, tile_count, wrap_stats


def _hidden_ids() -> set[int]:
    # Anki 기본 동작과 같게: 카드도 하위 덱도 없는 Default 덱은 숨긴다
    try:
        if mw.col.db.scalar("select 1 from cards where did = 1 or odid = 1 limit 1"):
            return set()
        return {1}
    except Exception:
        return set()


def _on_render(deck_browser, content) -> None:
    try:
        tree = mw.col.sched.deck_due_tree()
        hidden = _hidden_ids()
        new_tree = render_tree(
            tree,
            current_id=mw.col.decks.get_current_id(),
            hidden_ids=hidden,
        )
        # Review Heatmap은 폴더 이름 순서상 먼저 로드되어 stats에 잔디가 이미 들어 있다
        new_stats = wrap_stats(content.stats, color=tile_count(tree, hidden))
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
