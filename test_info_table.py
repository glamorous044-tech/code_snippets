"""Tests for info_table."""

import datetime
import json

import plotly.utils
import pytest
from dash import Dash, html

import info_table
from info_table import EMPTY_TEXT, EXAMPLE_HEADING, EXAMPLE_VALUES, MISSING_TEXT, build_app, build_info_table


def read_tree(component):
    """Read a component as the browser receives it: as dictionaries, lists and text."""
    return json.loads(json.dumps(component, cls=plotly.utils.PlotlyJSONEncoder))


def find_parts(tree, kind):
    """Find every part of one kind, such as "Tr", in a tree and in everything inside it, in their order."""
    if isinstance(tree, list):
        return [found for child in tree for found in find_parts(child, kind)]
    if not isinstance(tree, dict):
        return []
    inside = find_parts(tree["props"].get("children"), kind)
    return ([tree] if tree["type"] == kind else []) + inside


def read_text(tree):
    """Read the text that a part shows, with the text of everything inside it."""
    if isinstance(tree, list):
        return "".join(read_text(child) for child in tree)
    if isinstance(tree, dict):
        return read_text(tree["props"].get("children"))
    return "" if tree is None else str(tree)


def list_rows(tree):
    """List the rows of a table as pairs of the text of the name and the text of the value."""
    return [tuple(read_text(cell) for cell in row["props"]["children"]) for row in find_parts(tree, "Tr")]


def test_table_has_the_heading_and_one_row_for_each_name_in_the_given_order():
    tree = read_tree(build_info_table("Summary", {"Station": "ST3", "Day": "2024-10-06", "Files": "1,204"}))
    assert [read_text(caption) for caption in find_parts(tree, "Caption")] == ["Summary"]
    assert list_rows(tree) == [("Station", "ST3"), ("Day", "2024-10-06"), ("Files", "1,204")]


def test_heading_is_the_caption_and_a_name_is_the_header_of_its_row_for_a_screen_reader():
    tree = read_tree(build_info_table("Summary", {"Station": "ST3"}))
    (table,) = find_parts(tree, "Table")
    (row,) = find_parts(tree, "Tr")
    name_cell, value_cell = row["props"]["children"]
    assert table["props"]["children"][0]["type"] == "Caption"
    assert (name_cell["type"], name_cell["props"]["scope"], value_cell["type"]) == ("Th", "row", "Td")


def test_values_given_as_pairs_keep_their_order_and_a_name_that_comes_twice():
    pairs = [("File", "A_20241006.dat"), ["File", "A_2024281.dat"], ("Count", 2)]
    tree = read_tree(build_info_table("Files", pairs))
    assert list_rows(tree) == [("File", "A_20241006.dat"), ("File", "A_2024281.dat"), ("Count", "2")]


def test_pairs_can_come_from_something_that_is_gone_through_once():
    tree = read_tree(build_info_table("Summary", zip(["Station", "Day"], ["ST3", "2024-10-06"])))
    assert list_rows(tree) == [("Station", "ST3"), ("Day", "2024-10-06")]


def test_row_of_a_pandas_table_is_taken_as_it_is_with_its_numbers_as_text():
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    columns = {"PN": ["PN5"], "N": [np.int64(3)], "value": [np.float32("nan")], "share": [0.25]}
    tree = read_tree(build_info_table("Row", pd.DataFrame(columns).iloc[0]))
    assert list_rows(tree) == [("PN", "PN5"), ("N", "3"), ("value", MISSING_TEXT), ("share", "0.25")]


@pytest.mark.parametrize("value, text", [
    (1204, "1204"), (0, "0"), (2.5, "2.5"), (True, "True"), (False, "False"), ("", ""), ("a < b & c", "a < b & c"),
    (datetime.date(2024, 10, 6), "2024-10-06"), ([1, 2], "[1, 2]"), (10 ** 400, str(10 ** 400)),
])
def test_value_is_shown_as_its_text(value, text):
    tree = read_tree(build_info_table("Summary", {"Name": value}))
    assert list_rows(tree) == [("Name", text)]
    assert find_parts(tree, "Span") == []


@pytest.mark.parametrize("value", [None, float("nan")])
def test_value_that_is_none_or_nan_is_shown_as_the_missing_text_in_its_own_style(value):
    tree = read_tree(build_info_table("Summary", {"Note": value}))
    (mark,) = find_parts(tree, "Span")
    assert (read_text(mark), mark["props"]["style"]) == (MISSING_TEXT, info_table.MISSING_STYLE)
    assert list_rows(tree) == [("Note", MISSING_TEXT)]


def test_value_that_is_a_component_is_shown_as_it_is_even_when_it_holds_nothing():
    pairs = [("Report", html.A("open", href="/report")), ("Picture", html.Img(src="/picture.png"))]
    tree = read_tree(build_info_table("Summary", pairs))
    assert [(read_text(link), link["props"]["href"]) for link in find_parts(tree, "A")] == [("open", "/report")]
    assert [picture["props"]["src"] for picture in find_parts(tree, "Img")] == ["/picture.png"]
    assert find_parts(tree, "Span") == []


@pytest.mark.parametrize("heading", [None, ""])
def test_table_without_a_heading_has_no_caption(heading):
    tree = read_tree(build_info_table(heading, {"Station": "ST3"}))
    assert find_parts(tree, "Caption") == []
    assert list_rows(tree) == [("Station", "ST3")]


def test_heading_that_is_no_text_is_shown_as_its_text():
    tree = read_tree(build_info_table(2024, {"Station": "ST3"}))
    (caption,) = find_parts(tree, "Caption")
    assert caption["props"]["children"] == "2024"


def test_heading_that_is_a_component_is_shown_even_when_it_holds_nothing():
    tree = read_tree(build_info_table(html.Img(src="/picture.png"), {"Station": "ST3"}))
    (caption,) = find_parts(tree, "Caption")
    assert caption["props"]["children"]["props"]["src"] == "/picture.png"


def test_every_row_but_the_first_has_a_line_above_it():
    tree = read_tree(build_info_table("Summary", {"Station": "ST3", "Day": "2024-10-06", "Files": 1204}))
    styles = [row["props"]["style"] for row in find_parts(tree, "Tr")]
    assert styles == [info_table.FIRST_ROW_STYLE, info_table.ROW_STYLE, info_table.ROW_STYLE]
    assert "borderTop" in info_table.ROW_STYLE and "borderTop" not in info_table.FIRST_ROW_STYLE


@pytest.mark.parametrize("values", [{}, [], ()])
def test_table_without_values_says_so_in_one_line_across_both_columns(values):
    tree = read_tree(build_info_table("Summary", values))
    (row,) = find_parts(tree, "Tr")
    cell = row["props"]["children"]
    assert (cell["type"], cell["props"]["colSpan"], read_text(cell)) == ("Td", 2, EMPTY_TEXT)
    assert [read_text(caption) for caption in find_parts(tree, "Caption")] == ["Summary"]


@pytest.mark.parametrize("values", [None, "Station", b"Station", 5, 2.5])
def test_values_that_are_no_dictionary_and_no_list_of_pairs_are_refused_and_named(values):
    with pytest.raises(ValueError, match="dictionary or a list of") as refused:
        build_info_table("Summary", values)
    assert repr(values) in str(refused.value)


@pytest.mark.parametrize("entry", ["ab", "Station", ("a",), ("a", 1, 2), [], 5, None, {"a": 1}])
def test_entry_that_is_not_a_pair_is_refused_and_named(entry):
    with pytest.raises(ValueError, match="pair") as refused:
        build_info_table("Summary", [("Station", "ST3"), entry])
    assert repr(entry) in str(refused.value)


def test_style_is_added_to_the_look_of_the_frame_and_leaves_the_look_as_it_was():
    look = dict(info_table.FRAME_STYLE)
    wide = build_info_table("Summary", {"Station": "ST3"}, style={"width": "100%", "marginTop": "8px"})
    assert wide.style == {**look, "width": "100%", "marginTop": "8px"}
    assert info_table.FRAME_STYLE == look
    assert build_info_table("Summary", {"Station": "ST3"}).style == look


def test_same_call_twice_builds_the_same_table_and_leaves_the_values_as_they_were():
    values = {"Station": "ST3", "Files": 1204, "Note": None}
    first = read_tree(build_info_table("Summary", values))
    second = read_tree(build_info_table("Summary", values))
    assert first == second
    assert values == {"Station": "ST3", "Files": 1204, "Note": None}


def test_table_is_sent_to_the_browser_as_part_of_the_layout_of_an_app():
    link = html.A("open", href="/report")
    pairs = [("Day", datetime.date(2024, 10, 6)), ("Files", 1204), ("Note", None), ("Report", link)]
    shown = [("Day", "2024-10-06"), ("Files", "1204"), ("Note", MISSING_TEXT), ("Report", "open")]
    app = Dash(__name__)
    app.layout = html.Div(build_info_table("Summary", pairs))
    answer = app.server.test_client().get("/_dash-layout")
    assert answer.status_code == 200
    assert list_rows(answer.get_json()) == shown


def test_example_app_shows_the_example_table_and_importing_the_file_builds_no_app():
    assert not any(isinstance(value, Dash) for value in vars(info_table).values())
    tree = build_app().server.test_client().get("/_dash-layout").get_json()
    assert [read_text(caption) for caption in find_parts(tree, "Caption")] == [EXAMPLE_HEADING]
    assert [name for name, _ in list_rows(tree)] == list(EXAMPLE_VALUES)
