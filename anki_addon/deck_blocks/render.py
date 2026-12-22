"""덱 트리를 2열 컬러 타일 HTML로 바꾼다. aqt에 의존하지 않는 순수 함수라 테스트할 수 있다.

구조:
- 섹션 제목 없이 그리드 하나에 타일을 깐다.
- 타일 = 최상위 덱의 바로 아래 덱. 하위 덱이 없는 최상위 덱은 그 자체가 타일.
- 타일 위에 소속 최상위 덱 이름을 작게, 가운데 남은 카드 수를 크게 보여준다.
- 더 깊은 덱은 타일 안의 목록 (깊이마다 들여쓰기).
- 남은 카드가 없는 타일은 done으로 표시해 옅게 그린다.
- 이름 앞 번호("1.1. ")는 화면에서만 뗀다.

node는 Anki의 DeckTreeNode처럼 deck_id, name, children, new_count,
learn_count, review_count 속성을 가진 객체면 된다.
"""
from __future__ import annotations

import re
from html import escape
from pathlib import Path

PALETTE_SIZE = 6  # style.css의 .c0 ~ .c5
COLOR_NAMES = ["blue", "coral", "green", "orange", "purple", "teal"]  # c0 ~ c5
_CSS_PATH = Path(__file__).with_name("style.css")
_CHROME_PATH = Path(__file__).with_name("chrome.css")
_CHROME_CONTEXTS = {"TopToolbar", "DeckBrowserBottomBar"}
_NUM_PREFIX = re.compile(r"^\d+(?:\.\d+)*\.?\s+")


def _css() -> str:
    return _CSS_PATH.read_text(encoding="utf-8") if _CSS_PATH.exists() else ""


def chrome_head(context_name: str) -> str:
    """상단 메뉴와 덱 목록 하단 버튼에 넣을 <style>. 다른 화면이면 빈 문자열."""
    if context_name not in _CHROME_CONTEXTS:
        return ""
    return f"<style>{_CHROME_PATH.read_text(encoding='utf-8')}</style>"


def _label(name: str) -> str:
    stripped = _NUM_PREFIX.sub("", name)
    return escape(stripped or name)


def _total(n) -> int:
    return n.new_count + n.learn_count + n.review_count


def _gear(did: int) -> str:
    return (
        f'<a class="db-gear" title="Options" '
        f"onclick=\"event.stopPropagation(); return pycmd('opts:{did}');\">"
        "<img src='/_anki/imgs/gears.svg'></a>"
    )


def _subs(children, depth: int, hidden: set[int]) -> list[str]:
    out: list[str] = []
    for c in children:
        if c.deck_id in hidden:
            continue
        t = _total(c)
        out.append(
            f'<li class="db-sub depth-{depth}" '
            f"onclick=\"event.stopPropagation(); return pycmd('open:{c.deck_id}');\">"
            f'<span class="db-sub-name">{_label(c.name)}</span>'
            f'<span class="db-sub-n">{t if t else ""}</span></li>'
        )
        out.extend(_subs(c.children, depth + 1, hidden))
    return out


def _tile(n, color: int, parent: str | None, current_id: int, hidden: set[int]) -> str:
    total = _total(n)
    cls = f"db-tile c{color % PALETTE_SIZE}"
    if not total:
        cls += " done"
    if n.deck_id == current_id:
        cls += " current"

    parent_html = f'<span class="db-parent">{_label(parent)}</span>' if parent else "<span></span>"
    if total:
        parts = [
            f"{label} {v}"
            for label, v in (("New", n.new_count), ("Learn", n.learn_count), ("Due", n.review_count))
            if v
        ]
        body = f'<div class="db-total">{total}</div><div class="db-break">{" · ".join(parts)}</div>'
    else:
        body = '<div class="db-donemark">✓ Done</div>'

    subs = _subs(n.children, 1, hidden)
    sub_html = f'<ul class="db-subs">{"".join(subs)}</ul>' if subs else ""
    return (
        f'<div class="{cls}" data-did="{n.deck_id}" '
        f"onclick=\"return pycmd('open:{n.deck_id}');\">"
        f'<div class="db-tile-head">{parent_html}{_gear(n.deck_id)}</div>'
        f'<span class="db-name">{_label(n.name)}</span>'
        f"{body}{sub_html}</div>"
    )


def _entries(root, hidden: set[int]) -> list[tuple[object, str | None]]:
    """타일이 될 덱과 그 소속 최상위 덱 이름."""
    out: list[tuple[object, str | None]] = []
    for top in root.children:
        if top.deck_id in hidden:
            continue
        kids = [c for c in top.children if c.deck_id not in hidden]
        if kids:
            out.extend((k, top.name) for k in kids)
        else:
            out.append((top, None))
    return out


def _assign_colors(entries, colors: dict[str, str] | None) -> list[int]:
    """타일마다 색 번호. 설정에 이름이 있는 덱은 그 색을 고정으로 쓰고,
    나머지는 고정 색과 겹치지 않는 색을 순서대로 받는다 (다 쓰면 처음부터 다시)."""
    fixed: dict[int, int] = {}
    for i, (n, _) in enumerate(entries):
        name = _NUM_PREFIX.sub("", n.name) or n.name
        color = (colors or {}).get(name)
        if color in COLOR_NAMES:
            fixed[i] = COLOR_NAMES.index(color)
    free = [c for c in range(PALETTE_SIZE) if c not in fixed.values()] or list(range(PALETTE_SIZE))
    out, k = [], 0
    for i in range(len(entries)):
        if i in fixed:
            out.append(fixed[i])
        else:
            out.append(free[k % len(free)])
            k += 1
    return out


def tile_count(root, hidden_ids: set[int] | None = None) -> int:
    return len(_entries(root, set(hidden_ids or ())))


def free_color(root, hidden_ids: set[int] | None = None, colors: dict[str, str] | None = None) -> int:
    """어느 타일도 쓰지 않는 첫 색 번호 (잔디 색). 모두 쓰였으면 타일 다음 순번."""
    entries = _entries(root, set(hidden_ids or ()))
    used = _assign_colors(entries, colors)
    for c in range(PALETTE_SIZE):
        if c not in used:
            return c
    return len(entries) % PALETTE_SIZE


def render_tree(
    root, current_id: int, hidden_ids: set[int] | None = None, colors: dict[str, str] | None = None
) -> str:
    hidden = set(hidden_ids or ())
    entries = _entries(root, hidden)
    tiles = [
        _tile(n, c, parent, current_id, hidden)
        for (n, parent), c in zip(entries, _assign_colors(entries, colors))
    ]
    return (
        '<tr><td colspan="6" class="db-host">'
        f"<style>{_css()}</style>"
        f'<div class="db-root"><div class="db-grid">{"".join(tiles)}</div></div>'
        "</td></tr>"
    )
