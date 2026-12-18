"""덱 트리를 2열 블록 HTML로 바꾼다. aqt에 의존하지 않는 순수 함수라 테스트할 수 있다.

구조:
- 하위 덱이 있는 최상위 덱 → 섹션 제목
- 그 바로 아래 덱 → 큰 블록 (2열 그리드)
- 더 깊은 덱 → 블록 안의 목록 (깊이마다 들여쓰기)
- 하위 덱이 없는 최상위 덱 → 제목 없는 그리드의 블록

node는 Anki의 DeckTreeNode처럼 deck_id, name, children, new_count,
learn_count, review_count 속성을 가진 객체면 된다.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

_CSS_PATH = Path(__file__).with_name("style.css")


def _css() -> str:
    return _CSS_PATH.read_text(encoding="utf-8") if _CSS_PATH.exists() else ""


def _pill(kind: str, n: int) -> str:
    cls = f"db-pill {kind}" + ("" if n else " zero")
    return f'<span class="{cls}">{n}</span>'


def _counts(n) -> str:
    if not (n.new_count or n.learn_count or n.review_count):
        return '<div class="db-counts"><span class="db-done">✓ Done</span></div>'
    return (
        '<div class="db-counts">'
        + _pill("new", n.new_count)
        + _pill("learn", n.learn_count)
        + _pill("due", n.review_count)
        + "</div>"
    )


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
        out.append(
            f'<li class="db-sub depth-{depth}" '
            f"onclick=\"event.stopPropagation(); return pycmd('open:{c.deck_id}');\">"
            f'<span class="db-sub-name">{escape(c.name)}</span>'
            f"{_counts(c)}</li>"
        )
        out.extend(_subs(c.children, depth + 1, hidden))
    return out


def _card(n, current_id: int, hidden: set[int]) -> str:
    cls = "db-card current" if n.deck_id == current_id else "db-card"
    subs = _subs(n.children, 1, hidden)
    sub_html = f'<ul class="db-subs">{"".join(subs)}</ul>' if subs else ""
    return (
        f'<div class="{cls}" data-did="{n.deck_id}" '
        f"onclick=\"return pycmd('open:{n.deck_id}');\">"
        '<div class="db-card-head">'
        f'<span class="db-name">{escape(n.name)}</span>{_gear(n.deck_id)}'
        "</div>"
        f"{_counts(n)}{sub_html}</div>"
    )


def _grid(cards: list[str]) -> str:
    return f'<div class="db-grid">{"".join(cards)}</div>'


def render_tree(root, current_id: int, hidden_ids: set[int] | None = None) -> str:
    hidden = set(hidden_ids or ())
    parts: list[str] = []
    loose: list[str] = []  # 하위 덱이 없는 최상위 덱

    for top in root.children:
        if top.deck_id in hidden:
            continue
        kids = [c for c in top.children if c.deck_id not in hidden]
        if not kids:
            loose.append(_card(top, current_id, hidden))
            continue
        if loose:
            parts.append(_grid(loose))
            loose = []
        cur = " current" if top.deck_id == current_id else ""
        parts.append(
            '<div class="db-section">'
            f'<div class="db-section-head{cur}" '
            f"onclick=\"return pycmd('open:{top.deck_id}');\">"
            f'<span class="db-section-name">{escape(top.name)}</span>'
            f"{_counts(top)}{_gear(top.deck_id)}</div>"
            + _grid([_card(c, current_id, hidden) for c in kids])
            + "</div>"
        )
    if loose:
        parts.append(_grid(loose))

    legend = (
        '<div class="db-legend">'
        '<span class="db-pill new">New</span>'
        '<span class="db-pill learn">Learn</span>'
        '<span class="db-pill due">Due</span></div>'
    )
    return (
        '<tr><td colspan="6" class="db-host">'
        f"<style>{_css()}</style>"
        f'<div class="db-root">{legend}{"".join(parts)}</div>'
        "</td></tr>"
    )
