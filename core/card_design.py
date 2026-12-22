"""카드(복습 화면) CSS를 만든다. Deck Blocks 메인 화면과 같은 디자인.

- 문제는 덱 색 타일 위에 (영어 파랑, 중국어 코랄).
- 답을 열면 타일이 남색으로 바뀌고 (아래 가운데서 원이 퍼짐), 답이 아래에서 올라온다 (500ms).
- 품사 칩은 답 쪽에서만 보인다.

CSS만 바꾸므로 카드 내용과 복습 일정은 그대로다. 체스 카드는 tabletop-trainer가 CSS를 관리한다.
base.css / effects.css의 .tile .ans .sub 는 자리표시자로, 카드 종류마다 실제 선택자로 바꾼다.
"""
from __future__ import annotations

import re
from pathlib import Path

ASSETS = Path(__file__).with_name("card_design_assets")

# 덱 색 = Deck Blocks 타일 색. q 문제 타일, qh 문제 쪽 강조. n = 다크 모드
DECKS = {
    "en": {"q": "#4c7ef3", "qh": "#3566dd", "nq": "#3f6bd4", "nqh": "#8fb0ff"},
    "zh": {"q": "#ef6f5e", "qh": "#d4503f", "nq": "#cf5a4a", "nqh": "#ff9d90"},
}
ANSWER = {"a": "#2b3a6e", "ah": "#3d55b0", "na": "#34488f", "nah": "#a8b6ff"}  # 남색

LINKED = """.card .linked-word { color: var(--hi) !important; text-decoration: none !important; }
.card.nightMode .linked-word.linked-word, .card.night_mode .linked-word.linked-word { color: var(--hi) !important; text-decoration: none !important; }
.card .title:first-of-type .linked-word.linked-word.linked-word { color: #fff !important; text-decoration: underline dotted rgba(255,255,255,.45) !important; text-underline-offset: 5px; }"""

ZH = """.zh-text, .zh-sentence, [lang="zh-Hans"] { font-family: "LXGW WenKai GB", "PingFang SC", "Hiragino Sans GB", sans-serif; font-weight: 600; letter-spacing: 0; }
.pinyin, .pinyin-sub { font-family: -apple-system, "Segoe UI", sans-serif; }"""

# 카드 종류: (덱, 타일, 답 제목, 보조 글, 이 종류만의 규칙)
SPEC: dict[str, tuple[str, str, str | None, str | None, str]] = {
    "English Vocabulary": ("en", ".title", ".word", ".example", ""),
    "English Sentence": ("en", ".title:first-of-type", "#alm-sentence-title", None, LINKED + """
#alm-sentence-title { font-size: 28px; line-height: 1.35; }
@media (min-width: 700px) { #alm-sentence-title { font-size: 36px; } }"""),
    "English Grammar": ("en", "#sentence, #sentence-back, .title:first-of-type", "#alm-sentence-title",
                        "#sentence ~ .example, #sentence-back ~ .example", LINKED + """
#sentence, #sentence-back { font-size: 28px; line-height: 1.35; }
#sentence-back span[style] { color: #fff !important; text-decoration: underline; text-decoration-thickness: 3px; text-underline-offset: 5px; text-decoration-color: rgba(255,255,255,.55); }
#alm-sentence-title { font-size: 28px; line-height: 1.35; }
.options-container { display: flex; flex-direction: column; gap: 10px; padding: 18px 0 0; }
.opt-item { margin: 0; padding: 15px 20px; border: 0 !important; border-radius: 18px; background: var(--panel) !important; color: var(--ink) !important; font-size: 19px; font-weight: 500 !important; line-height: 1.4; text-align: left; box-shadow: none; }
.opt-item strong { color: var(--mute); font-weight: 700; margin-right: 6px; }
#options-back .opt-item:is([style*="22c55e"], [style*="34, 197, 94"]) { background: var(--a) !important; color: #fff !important; font-weight: 700 !important; }
#options-back .opt-item:is([style*="22c55e"], [style*="34, 197, 94"]) strong { color: rgba(255,255,255,.75); }
@media (min-width: 700px) { #sentence, #sentence-back, #alm-sentence-title { font-size: 36px; } .opt-item { font-size: 22px; padding: 18px 24px; } }"""),
    "Chinese Vocabulary": ("zh", ".title:first-of-type", ".word", ".example, .pinyin", "ZH_FONT\n" + ZH + """
.card .pinyin { font-size: 20px; font-weight: 500; color: var(--sub); padding-top: 4px; }
.title .pinyin { color: rgba(255,255,255,.85); padding: 6px 0 0; }
.word + .pinyin { padding-top: 2px; }
.pinyin-sub { display: block; font-size: 16px; color: var(--mute); }
.title.zh-text, .word.zh-text { font-size: 44px; }
.example.zh-text { font-size: 23px; }
@media (min-width: 700px) { .title.zh-text, .word.zh-text { font-size: 60px; } .example.zh-text { font-size: 27px; } }"""),
    "Chinese Sentence": ("zh", ".title:first-of-type", ".title:not(:first-of-type)", None, "ZH_FONT\n" + ZH + LINKED + """
.title.zh-sentence { font-size: 34px; line-height: 1.4; }
.title:not(:first-of-type) { font-size: 28px; line-height: 1.4; }
.title.zh-sentence:not(:first-of-type) { font-size: 34px; }
.pinyin { padding-top: 8px; font-size: 19px; font-weight: 500; line-height: 1.5; letter-spacing: 0; color: var(--sub); }
.title:first-of-type .pinyin { color: rgba(255,255,255,.85); }
@media (min-width: 700px) { .title.zh-sentence { font-size: 44px; } .title:not(:first-of-type) { font-size: 36px; } .pinyin { font-size: 23px; } }"""),
    "Basic": ("en", "#front-content", "#back-content", "#extra-content", """
.topic { position: absolute; z-index: 1; top: 38px; left: calc(var(--pad) + 22px); padding: 6px 11px; border-radius: 99px; background: rgba(255,255,255,.22); color: #fff; font-size: 13px; font-weight: 700; line-height: 1; }
#front-content p, #back-content p, #extra-content p { margin: 0 0 .4em; }
#front-content p:last-child, #back-content p:last-child { margin: 0; }
#extra-content:empty { display: none; }
.topic:empty { display: none; }
@media (min-width: 700px) { .topic { top: 64px; left: calc(var(--pad) + 34px); } }"""),
}


def _palette(deck: str) -> str:
    d = DECKS[deck]
    return (
        f".card {{ --q: {d['q']}; --qh: {d['qh']}; --a: {ANSWER['a']}; --ah: {ANSWER['ah']}; }}\n"
        f".card.nightMode, .card.night_mode {{ --q: {d['nq']}; --qh: {d['nqh']}; "
        f"--a: {ANSWER['na']}; --ah: {ANSWER['nah']}; }}\n"
    )


def _place(css: str, tile: str, ans: str | None, sub: str | None) -> str:
    css = re.sub(r"\.tile\b", f":is({tile})", css)
    css = re.sub(r"\.ans\b", f":is({ans or '.x-none'})", css)
    return re.sub(r"\.sub\b", f":is({sub or '.x-none'})", css)


def build(model: str) -> str:
    deck, tile, ans, sub, extra = SPEC[model]
    base = (ASSETS / "base.css").read_text(encoding="utf-8")
    effects = (ASSETS / "effects.css").read_text(encoding="utf-8")
    extra = extra.replace("ZH_FONT", (ASSETS / "zh_font.css").read_text(encoding="utf-8"))
    return (
        _place(base, tile, ans, sub)
        + "\n/* ----- deck colour ----- */\n" + _palette(deck)
        + "\n" + _place(effects, tile, ans, sub)
        + "\n/* ----- this card type ----- */\n" + extra.strip() + "\n"
    )


def build_all() -> dict[str, str]:
    return {m: build(m) for m in SPEC}


_UNCLOSED_TITLE = re.compile(r'(<div class="title">\s*\{\{해설\}\}\s*)(?=<div class="deck">)')


def fix_grammar_card3_front(front: str) -> str:
    """English Grammar 'Card 3' 앞면은 title div가 닫히지 않아 뒷면의 답이 문제 타일 안에 들어간다."""
    return _UNCLOSED_TITLE.sub(lambda m: m.group(1).rstrip() + "\n</div>\n\n", front)
