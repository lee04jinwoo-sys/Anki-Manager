"""복습 기록으로 잔디 패널 HTML을 만든다. aqt에 의존하지 않는 순수 함수.

counts는 {며칠 전: 복습 횟수}. 0이 오늘(Anki 하루 기준)이다.
패널 구성은 덱 타일과 같다: 작은 라벨 → 이름 → 큰 숫자 → 구분선 → 내용.
"""
from __future__ import annotations

from datetime import date, timedelta

WEEKS = 53
PALETTE_SIZE = 6  # style.css의 .c0 ~ .c5
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def streaks(counts: dict[int, int]) -> tuple[int, int]:
    """(현재, 최장) 연속 공부 일수. 오늘 아직 안 했으면 어제부터 센다."""
    days = sorted(d for d, n in counts.items() if n > 0 and d >= 0)
    current = longest = run = 0
    prev = None
    for d in days:
        run = run + 1 if prev is not None and d == prev + 1 else 1
        longest = max(longest, run)
        prev = d
    active = set(days)
    d = 0 if 0 in active else 1
    while d in active:
        current, d = current + 1, d + 1
    return current, longest


def _thresholds(values: list[int]) -> list[int]:
    """공부한 날의 사분위 경계. 늘 많이 하는 사람도 날마다 차이가 보인다."""
    v = sorted(values)
    return [v[len(v) * q // 4] for q in (1, 2, 3)] if v else []


def _level(n: int, limits: list[int]) -> int:
    return 1 + sum(n >= x for x in limits) if n else 0


def _tooltip(d: date, n: int) -> str:
    what = "no reviews" if not n else "1 review" if n == 1 else f"{n:,} reviews"
    return f"{_MONTHS[d.month - 1]} {d.day}, {d.year}: {what}"


def _stat(value: str, label: str) -> str:
    return f'<div class="db-stat"><b>{value}</b><span>{label}</span></div>'


def render_activity(counts: dict[int, int], today: date, color: int, stats: str) -> str:
    since_sunday = (today.weekday() + 1) % 7
    total_days = (WEEKS - 1) * 7 + since_sunday + 1
    window = {d: n for d, n in counts.items() if 0 <= d < total_days and n > 0}
    limits = _thresholds(list(window.values()))

    cells: list[str] = []
    months: list[tuple[int, str]] = []
    for i in range(total_days):
        ago = total_days - 1 - i
        day = today - timedelta(days=ago)
        n = window.get(ago, 0)
        cls = f"l{_level(n, limits)}" + (" today" if not ago else "")
        cells.append(f'<i class="{cls}" title="{_tooltip(day, n)}"></i>')
        if day.day == 1:
            col = i // 7 + 1
            if col <= WEEKS - 1 and (not months or col - months[-1][0] >= 3):
                months.append((col, _MONTHS[day.month - 1]))

    current, longest = streaks(counts)
    average = sum(window.values()) // len(window) if window else 0
    month_html = "".join(f'<span style="grid-column:{c}">{m}</span>' for c, m in months)
    return (
        f'<div class="db-root db-stats"><div class="db-panel c{color % PALETTE_SIZE}">'
        '<span class="db-parent">Activity</span>'
        '<div class="db-panel-top"><div>'
        '<span class="db-name">Day streak</span>'
        f'<div class="db-total">{current:,}</div></div>'
        '<div class="db-stat-row">'
        + _stat(f"{longest:,}", "Longest")
        + _stat(f"{average:,}", "Daily average")
        + _stat(f"{sum(window.values()):,}", "Past year")
        + "</div></div>"
        f'<div class="db-break">{stats}</div>'
        f'<div class="db-cal"><div class="db-months">{month_html}</div>'
        f'<div class="db-days">{"".join(cells)}</div></div>'
        "</div></div>"
    )
