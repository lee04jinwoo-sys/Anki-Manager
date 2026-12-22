"""core/card_design.py — 카드 CSS(덱 색 타일, 답은 남색, 원이 퍼지는 전환)를 만드는 순수 함수 테스트."""
import re

from core import card_design as cd

ENGLISH = ["English Vocabulary", "English Sentence", "English Grammar", "Basic"]
CHINESE = ["Chinese Vocabulary", "Chinese Sentence"]


def test_builds_css_for_every_card_type_in_use():
    assert sorted(cd.build_all()) == sorted(ENGLISH + CHINESE)


def test_no_placeholder_selector_is_left_and_braces_balance():
    for name, css in cd.build_all().items():
        assert not re.search(r"\.(tile|ans|sub)\b", css), name
        assert css.count("{") == css.count("}"), name


def test_question_tile_uses_the_deck_colour():
    css = cd.build_all()
    for name in ENGLISH:
        assert "--q: #4c7ef3" in css[name], name
    for name in CHINESE:
        assert "--q: #ef6f5e" in css[name], name


def test_answer_tile_is_navy_in_light_and_night_mode():
    for name, css in cd.build_all().items():
        assert "--a: #2b3a6e" in css, name
        assert "--a: #34488f" in css, name  # 다크 모드: 검은 배경에서도 색이 바뀐 게 보이게


def test_reveal_effect_is_circle_tile_and_answer_rising_in_500ms():
    for name, css in cd.build_all().items():
        assert "--dur: 500ms" in css, name
        assert "@keyframes fxCircle" in css and "@keyframes fxUp" in css, name
        assert "animation: fxCircle var(--dur)" in css, name


def test_part_of_speech_chips_are_hidden_on_the_question_side():
    for name, css in cd.build_all().items():
        assert ".card:not(:has(hr)) .pos { display: none; }" in css, name


def test_old_flip_animation_cannot_hide_the_answer():
    # 템플릿이 넣는 .anim-ready 규칙이 답 등장 효과를 끄지 못해야 한다
    for name, css in cd.build_all().items():
        assert "fxUp var(--dur)" in css and "both !important" in css, name


def test_chinese_cards_keep_their_font():
    for name in CHINESE:
        assert '@font-face' in cd.build_all()[name] and "LXGW WenKai GB" in cd.build_all()[name]


def test_grammar_card3_front_gets_its_missing_closing_div():
    broken = '<div class="title">\n\n{{해설}}\n\n\n<div class="deck">{{Deck}}</div>'
    fixed = cd.fix_grammar_card3_front(broken)
    assert fixed.count("<div") == fixed.count("</div>")
    assert fixed.index("</div>") < fixed.index('<div class="deck">')
    assert cd.fix_grammar_card3_front(fixed) == fixed  # 두 번 적용해도 같다


def test_grammar_correct_option_matches_the_colour_as_the_browser_writes_it():
    # 템플릿 스크립트가 item.style.borderColor = "#22c55e" 로 넣으면 style 속성에는 rgb(34, 197, 94)로 남는다
    css = cd.build("English Grammar")
    assert '[style*="34, 197, 94"]' in css


def test_basic_topic_chip_is_hidden_when_the_card_has_no_topic():
    assert ".topic:empty { display: none; }" in cd.build("Basic")


def test_linked_words_are_marked_by_colour_not_underline():
    # 문장에 연결 단어가 여럿이면 밑줄이 문장을 산만하게 만든다. 타일 안에서만 옅은 점선으로 표시
    for name in ["English Sentence", "English Grammar", "Chinese Sentence"]:
        css = cd.build(name)
        assert "text-decoration: none !important" in css, name
        assert "text-decoration: underline dotted rgba(255,255,255,.45) !important" in css, name


def test_night_background_beats_ankis_own_body_rule():
    # Anki 데스크톱 reviewer.css의 body.nightMode { background-color: var(--canvas) }(0,1,1)가
    # .card { background }(0,1,0)를 이긴다. 다크 모드 규칙에서 배경을 다시 지정해야 카드 배경이 나온다
    for name, css in cd.build_all().items():
        night = css[css.index(".card.nightMode, .card.night_mode {"):]
        assert "background-color: var(--bg);" in night[: night.index("}")], name
