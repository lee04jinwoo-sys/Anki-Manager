"""anki_addon/deck_blocks/render.py — 덱 목록을 2열 컬러 타일 HTML로 바꾸는 순수 함수 테스트.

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
        node(311, "Endgames", [node(3111, "Rook", learn=2)], learn=2),
        node(312, "My Blunders"),
    ], learn=2)
    etc = node(3, "3. Etc", [chess, node(32, "Hanja"), node(33, "Japanese")], learn=2)
    return node(0, "", [language, etc])


def tiles(html):
    return re.findall(r'<div class="db-tile[^"]*" data-did="(\d+)"', html)


def tile(html, did):
    start = html.index(f'data-did="{did}"')
    nxt = html.find('<div class="db-tile c', start)
    return html[start: nxt if nxt != -1 else len(html)]


def test_no_section_headers_only_one_flat_grid():
    html = render.render_tree(tree(), current_id=0)
    assert "db-section" not in html
    assert html.count('class="db-grid"') == 1


def test_second_level_decks_and_top_level_leaves_become_tiles_in_order():
    html = render.render_tree(tree(), current_id=0)
    assert tiles(html) == ["11", "12", "31", "32", "33"]
    leaf_root = node(0, "", [node(5, "Solo", due=2), node(6, "Other")])
    assert tiles(render.render_tree(leaf_root, current_id=0)) == ["5", "6"]


def test_tile_shows_parent_label_and_name_without_number_prefix():
    html = render.render_tree(tree(), current_id=0)
    t = tile(html, 11)
    assert '<span class="db-parent">Language</span>' in t
    assert '<span class="db-name">English</span>' in t
    assert "1.1." not in t


def test_top_level_leaf_tile_has_no_parent_label():
    html = render.render_tree(node(0, "", [node(5, "Solo", due=2)]), current_id=0)
    assert 'class="db-parent"' not in html


def test_big_number_is_total_remaining_with_breakdown():
    html = render.render_tree(tree(), current_id=0)
    t = tile(html, 11).split('<ul class="db-subs">')[0]
    assert '<div class="db-total">10</div>' in t
    assert "New 3" in t and "Due 7" in t
    assert "Learn" not in t  # 0인 항목은 생략


def test_tiles_get_cycling_colors_in_order():
    html = render.render_tree(tree(), current_id=0)
    colors = re.findall(r'<div class="db-tile (c\d)', html)
    assert colors == ["c0", "c1", "c2", "c3", "c4"]
    many = node(0, "", [node(i, f"D{i}", due=1) for i in range(1, 10)])
    colors = re.findall(r'<div class="db-tile (c\d)', render.render_tree(many, current_id=0))
    assert colors[render.PALETTE_SIZE] == "c0"  # 팔레트 끝나면 처음 색으로


def tile_colors(html):
    return dict(re.findall(r'<div class="db-tile (c\d)[^>]*>.*?<span class="db-name">([^<]+)</span>', html))


def test_named_decks_keep_their_color_when_order_changes():
    names = {"Chinese": "coral", "English": "blue"}
    a = tile_colors(render.render_tree(tree(), current_id=0, colors=names))
    t = tree()
    t.children[0].children.reverse()  # Chinese 먼저
    b = tile_colors(render.render_tree(t, current_id=0, colors=names))
    assert {v: k for k, v in a.items()}["English"] == "c0"
    assert {v: k for k, v in a.items()}["Chinese"] == "c1"
    assert {v: k for k, v in b.items()}["English"] == "c0"
    assert {v: k for k, v in b.items()}["Chinese"] == "c1"


def test_unnamed_decks_take_colors_no_named_deck_uses():
    html = render.render_tree(tree(), current_id=0, colors={"English": "coral"})
    by_name = {v: k for k, v in tile_colors(html).items()}
    assert by_name["English"] == "c1"
    assert [by_name[n] for n in ("Chinese", "Chess", "Hanja", "Japanese")] == ["c0", "c2", "c3", "c4"]


def test_unknown_color_name_is_ignored():
    html = render.render_tree(tree(), current_id=0, colors={"English": "nope"})
    assert {v: k for k, v in tile_colors(html).items()}["English"] == "c0"


def test_heatmap_color_is_one_no_tile_uses():
    names = {"English": "blue", "Chinese": "coral", "Chess": "green", "Hanja": "orange", "Japanese": "teal"}
    assert render.free_color(tree(), colors=names) == 4  # purple
    assert render.free_color(tree()) == 5  # 순서대로면 타일 5개가 c0~c4


def test_finished_tile_is_marked_done():
    html = render.render_tree(tree(), current_id=0)
    assert re.search(r'<div class="db-tile c\d done" data-did="12"', html)
    t = tile(html, 12)
    assert "✓ Done" in t
    assert "db-total" not in t
    assert not re.search(r'<div class="db-tile c\d done" data-did="11"', html)


def test_subdecks_are_listed_inside_tile_with_depth():
    html = render.render_tree(tree(), current_id=0)
    english = tile(html, 11)
    for did in (111, 112, 113):
        assert f"pycmd('open:{did}')" in english
    chess = tile(html, 31)
    assert "pycmd('open:3111')" in chess
    assert 'class="db-sub depth-2"' in chess
    assert '<span class="db-sub-n">2</span>' in chess
    # 남은 카드가 없는 하위 덱은 숫자 자리를 비운다
    assert '<span class="db-sub-n"></span>' in english


def test_gear_button_opens_options_without_opening_deck():
    html = render.render_tree(tree(), current_id=0)
    assert "pycmd('opts:11')" in html
    gear = re.search(r'<a class="db-gear"[^>]*>', html).group(0)
    assert "stopPropagation" in gear


def test_current_deck_is_marked():
    html = render.render_tree(tree(), current_id=12)
    assert re.search(r'<div class="db-tile c\d[^"]* current" data-did="12"', html)
    assert not re.search(r'<div class="db-tile c\d[^"]* current" data-did="11"', html)


def test_names_are_escaped():
    root = node(0, "", [node(5, "<script>x</script>")])
    html = render.render_tree(root, current_id=0)
    assert "<script>x" not in html
    assert "&lt;script&gt;x" in html


def test_hidden_decks_are_skipped():
    root = node(0, "", [node(1, "Default"), node(5, "Solo")])
    html = render.render_tree(root, current_id=0, hidden_ids={1})
    assert tiles(html) == ["5"]


def test_output_is_wrapped_as_a_single_table_row():
    # Anki가 tree를 <table> 안에 넣으므로 한 줄짜리 행으로 감싸야 한다
    html = render.render_tree(tree(), current_id=0)
    assert html.startswith("<tr><td")
    assert html.rstrip().endswith("</td></tr>")


def test_tile_count_matches_rendered_tiles():
    assert render.tile_count(tree()) == 5
    assert render.tile_count(node(0, "", [node(1, "Default"), node(5, "Solo")]), {1}) == 1


def test_menu_style_applies_only_to_top_menu_and_deck_list_buttons():
    for name in ("TopToolbar", "DeckBrowserBottomBar"):
        head = render.chrome_head(name)
        assert head.startswith("<style>") and ".hitem" in head
    # 복습 화면(카드)이나 편집기에는 스타일을 넣지 않는다
    for name in ("Reviewer", "ReviewerBottomBar", "Editor", "DeckBrowser", "NoneType"):
        assert render.chrome_head(name) == ""
