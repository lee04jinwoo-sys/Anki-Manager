"""anki_addon/deck_blocks/render.py — 덱 목록을 2열 블록 HTML로 바꾸는 순수 함수 테스트.

애드온 패키지의 __init__.py는 aqt를 import하므로, render.py만 경로로 불러온다.
"""
import importlib.util
import re
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "deck_blocks_render", ROOT / "anki_addon" / "deck_blocks" / "render.py"
)
render = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render)


def node(did, name, children=(), new=0, learn=0, due=0):
    return SimpleNamespace(
        deck_id=did, name=name, children=list(children),
        new_count=new, learn_count=learn, review_count=due,
    )


def tree():
    english = node(11, "1.1. English", [
        node(111, "Grammar", new=3),
        node(112, "Sentence"),
        node(113, "Vocabulary", due=7),
    ], new=3, due=7)
    chinese = node(12, "1.2. Chinese", [node(121, "Sentence"), node(122, "Vocabulary")])
    language = node(1001, "1. Language", [english, chinese], new=3, due=7)
    chess = node(31, "Chess", [
        node(311, "Endgames", [node(3111, "Rook")]),
        node(312, "My Blunders"),
    ])
    etc = node(3, "3. Etc", [chess, node(32, "Hanja"), node(33, "Japanese")])
    return node(0, "", [language, etc])


def cards(html):
    return re.findall(r'<div class="db-card[^"]*" data-did="(\d+)"', html)


def test_top_level_decks_become_section_headers():
    html = render.render_tree(tree(), current_id=0)
    assert html.count('class="db-section"') == 2
    assert "1. Language" in html and "3. Etc" in html
    assert "pycmd('open:1001')" in html


def test_second_level_decks_become_cards_in_a_grid():
    html = render.render_tree(tree(), current_id=0)
    assert cards(html) == ["11", "12", "31", "32", "33"]
    assert html.count('class="db-grid"') == 2


def test_deeper_decks_are_listed_inside_their_card():
    html = render.render_tree(tree(), current_id=0)
    english = html.split('data-did="11"')[1].split('data-did="12"')[0]
    for did in (111, 112, 113):
        assert f"pycmd('open:{did}')" in english
    chess = html.split('data-did="31"')[1].split('data-did="32"')[0]
    # 3단계(Rook)도 들여쓰기 한 단계 더해서 카드 안에 나온다
    assert "pycmd('open:3111')" in chess
    assert 'class="db-sub depth-2"' in chess


def test_counts_show_numbers_and_zero_is_muted():
    html = render.render_tree(tree(), current_id=0)
    english = html.split('data-did="11"')[1].split('data-did="12"')[0]
    assert '<span class="db-pill new">3</span>' in english
    assert '<span class="db-pill due">7</span>' in english
    assert '<span class="db-pill learn zero">0</span>' in english


def test_gear_button_opens_options_without_opening_deck():
    html = render.render_tree(tree(), current_id=0)
    assert "pycmd('opts:11')" in html
    gear = re.search(r'<a class="db-gear"[^>]*>', html).group(0)
    assert "stopPropagation" in gear


def test_current_deck_is_marked():
    html = render.render_tree(tree(), current_id=12)
    assert '<div class="db-card current" data-did="12"' in html


def test_names_are_escaped():
    root = node(0, "", [node(5, "<script>x</script>")])
    html = render.render_tree(root, current_id=0)
    assert "<script>x" not in html
    assert "&lt;script&gt;x" in html


def test_top_level_leaf_decks_become_cards_without_header():
    root = node(0, "", [node(5, "Solo", due=2), node(6, "Other")])
    html = render.render_tree(root, current_id=0)
    assert 'class="db-section"' not in html
    assert cards(html) == ["5", "6"]


def test_hidden_decks_are_skipped():
    root = node(0, "", [node(1, "Default"), node(5, "Solo")])
    html = render.render_tree(root, current_id=0, hidden_ids={1})
    assert cards(html) == ["5"]


def test_output_is_wrapped_as_a_single_table_row():
    # Anki가 tree를 <table> 안에 넣으므로 한 줄짜리 행으로 감싸야 한다
    html = render.render_tree(tree(), current_id=0)
    assert html.startswith("<tr><td")
    assert html.rstrip().endswith("</td></tr>")


def test_all_zero_deck_shows_done_instead_of_zero_pills():
    html = render.render_tree(tree(), current_id=0)
    chinese = html.split('data-did="12"')[1].split('data-did="31"')[0]
    assert "db-pill" not in chinese
    assert 'class="db-done"' in chinese
    # 숫자가 하나라도 있으면 Done 표시 없이 배지를 그대로 보여준다
    english = html.split('data-did="11"')[1].split('data-did="12"')[0]
    head = english.split('<ul class="db-subs">')[0]
    assert 'class="db-done"' not in head
