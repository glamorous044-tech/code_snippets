"""Tests for table_widget."""

import datetime
import json

import plotly.utils
import pytest
from dash import Dash, html

import table_widget as widget_module
from table_widget import EMPTY_TEXT, EXAMPLE_HEADING, EXAMPLE_VALUES, MISSING_TEXT, build_app, table_widget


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


def find_rows(tree):
    """Find the rows under the heading of a table, in their order."""
    return [row for body in find_parts(tree, "Tbody") for row in find_parts(body, "Tr")]


def list_rows(tree):
    """List the rows under the heading as pairs of the text of the name and the text of the value."""
    return [tuple(read_text(cell) for cell in row["props"]["children"]) for row in find_rows(tree)]


def read_headings(tree):
    """Read the texts of the cells in the head of a table, which holds its heading."""
    return [read_text(cell) for head in find_parts(tree, "Thead") for cell in find_parts(head, "Th")]


def test_table_has_the_heading_and_one_row_for_each_name_in_the_given_order():
    tree = read_tree(table_widget("Summary", {"Station": "ST3", "Day": "2024-10-06", "Files": "1,204"}))
    assert read_headings(tree) == ["Summary"]
    assert list_rows(tree) == [("Station", "ST3"), ("Day", "2024-10-06"), ("Files", "1,204")]


def test_heading_is_the_first_row_of_the_table_and_not_a_caption_that_a_style_sheet_can_move_below_the_rows():
    tree = read_tree(table_widget("Summary", {"Station": "ST3", "Day": "2024-10-06"}))
    (table,) = find_parts(tree, "Table")
    assert [part["type"] for part in table["props"]["children"]] == ["Thead", "Tbody"]
    assert find_parts(tree, "Caption") == []
    assert [row["props"]["children"]["type"] for row in find_parts(find_parts(tree, "Thead")[0], "Tr")] == ["Th"]
    assert not any("caption" in name.lower() for name in widget_module.HEADING_STYLE)


def test_heading_stays_above_the_rows_when_its_style_is_replaced(monkeypatch):
    monkeypatch.setattr(widget_module, "HEADING_STYLE", {"color": "#000000"})
    tree = read_tree(table_widget("Summary", {"Station": "ST3"}))
    (table,) = find_parts(tree, "Table")
    assert [part["type"] for part in table["props"]["children"]] == ["Thead", "Tbody"]
    (heading_cell,) = find_parts(find_parts(tree, "Thead")[0], "Th")
    assert (read_text(heading_cell), heading_cell["props"]["style"]) == ("Summary", {"color": "#000000"})


def test_heading_is_the_header_of_both_columns_and_a_name_is_the_header_of_its_row_for_a_screen_reader():
    tree = read_tree(table_widget("Summary", {"Station": "ST3"}))
    (heading_cell,) = find_parts(find_parts(tree, "Thead")[0], "Th")
    assert (heading_cell["props"]["colSpan"], heading_cell["props"]["scope"]) == (2, "col")
    assert heading_cell["props"]["style"] == widget_module.HEADING_STYLE
    (row,) = find_rows(tree)
    name_cell, value_cell = row["props"]["children"]
    assert (name_cell["type"], name_cell["props"]["scope"], value_cell["type"]) == ("Th", "row", "Td")


def test_values_given_as_pairs_keep_their_order_and_a_name_that_comes_twice():
    pairs = [("File", "A_20241006.dat"), ["File", "A_2024281.dat"], ("Count", 2)]
    tree = read_tree(table_widget("Files", pairs))
    assert list_rows(tree) == [("File", "A_20241006.dat"), ("File", "A_2024281.dat"), ("Count", "2")]


def test_pairs_can_come_from_something_that_is_gone_through_once():
    tree = read_tree(table_widget("Summary", zip(["Station", "Day"], ["ST3", "2024-10-06"])))
    assert list_rows(tree) == [("Station", "ST3"), ("Day", "2024-10-06")]


def test_row_of_a_pandas_table_is_taken_as_it_is_with_its_numbers_as_text():
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    columns = {"PN": ["PN5"], "N": [np.int64(3)], "value": [np.float32("nan")], "share": [0.25]}
    tree = read_tree(table_widget("Row", pd.DataFrame(columns).iloc[0]))
    assert list_rows(tree) == [("PN", "PN5"), ("N", "3"), ("value", MISSING_TEXT), ("share", "0.25")]


@pytest.mark.parametrize("value, text", [
    (1204, "1204"), (0, "0"), (2.5, "2.5"), (True, "True"), (False, "False"), ("", ""), ("a < b & c", "a < b & c"),
    (datetime.date(2024, 10, 6), "2024-10-06"), ([1, 2], "[1, 2]"), (10 ** 400, str(10 ** 400)),
])
def test_value_is_shown_as_its_text(value, text):
    tree = read_tree(table_widget("Summary", {"Name": value}))
    assert list_rows(tree) == [("Name", text)]
    assert find_parts(tree, "Span") == []


@pytest.mark.parametrize("value", [None, float("nan")])
def test_value_that_is_none_or_nan_is_shown_as_the_missing_text_in_its_own_style(value):
    tree = read_tree(table_widget("Summary", {"Note": value}))
    (mark,) = find_parts(tree, "Span")
    assert (read_text(mark), mark["props"]["style"]) == (MISSING_TEXT, widget_module.MISSING_STYLE)
    assert list_rows(tree) == [("Note", MISSING_TEXT)]


def test_value_that_is_a_component_is_shown_as_it_is_even_when_it_holds_nothing():
    pairs = [("Report", html.A("open", href="/report")), ("Picture", html.Img(src="/picture.png"))]
    tree = read_tree(table_widget("Summary", pairs))
    assert [(read_text(link), link["props"]["href"]) for link in find_parts(tree, "A")] == [("open", "/report")]
    assert [picture["props"]["src"] for picture in find_parts(tree, "Img")] == ["/picture.png"]
    assert find_parts(tree, "Span") == []


@pytest.mark.parametrize("heading", [None, ""])
def test_table_without_a_heading_has_no_head(heading):
    tree = read_tree(table_widget(heading, {"Station": "ST3"}))
    assert find_parts(tree, "Thead") == [] and find_parts(tree, "Caption") == []
    assert list_rows(tree) == [("Station", "ST3")]


def test_heading_that_is_no_text_is_shown_as_its_text():
    tree = read_tree(table_widget(2024, {"Station": "ST3"}))
    (heading_cell,) = find_parts(find_parts(tree, "Thead")[0], "Th")
    assert heading_cell["props"]["children"] == "2024"


def test_heading_that_is_a_component_is_shown_even_when_it_holds_nothing():
    tree = read_tree(table_widget(html.Img(src="/picture.png"), {"Station": "ST3"}))
    (heading_cell,) = find_parts(find_parts(tree, "Thead")[0], "Th")
    assert heading_cell["props"]["children"]["props"]["src"] == "/picture.png"


def test_every_row_but_the_first_has_a_line_above_it():
    tree = read_tree(table_widget("Summary", {"Station": "ST3", "Day": "2024-10-06", "Files": 1204}))
    styles = [row["props"]["style"] for row in find_rows(tree)]
    assert styles == [widget_module.FIRST_ROW_STYLE, widget_module.ROW_STYLE, widget_module.ROW_STYLE]
    assert "borderTop" in widget_module.ROW_STYLE and "borderTop" not in widget_module.FIRST_ROW_STYLE


@pytest.mark.parametrize("values", [{}, [], ()])
def test_table_without_values_says_so_in_one_line_across_both_columns(values):
    tree = read_tree(table_widget("Summary", values))
    (row,) = find_rows(tree)
    cell = row["props"]["children"]
    assert (cell["type"], cell["props"]["colSpan"], read_text(cell)) == ("Td", 2, EMPTY_TEXT)
    assert read_headings(tree) == ["Summary"]


@pytest.mark.parametrize("values", [None, "Station", b"Station", 5, 2.5])
def test_values_that_are_no_dictionary_and_no_list_of_pairs_are_refused_and_named(values):
    with pytest.raises(ValueError, match="dictionary or a list of") as refused:
        table_widget("Summary", values)
    assert repr(values) in str(refused.value)


@pytest.mark.parametrize("entry", ["ab", "Station", ("a",), ("a", 1, 2), [], 5, None, {"a": 1}])
def test_entry_that_is_not_a_pair_is_refused_and_named(entry):
    with pytest.raises(ValueError, match="pair") as refused:
        table_widget("Summary", [("Station", "ST3"), entry])
    assert repr(entry) in str(refused.value)


def test_style_is_added_to_the_look_of_the_frame_and_leaves_the_look_as_it_was():
    look = dict(widget_module.FRAME_STYLE)
    wide = table_widget("Summary", {"Station": "ST3"}, style={"width": "100%", "marginTop": "8px"})
    assert wide.style == {**look, "width": "100%", "marginTop": "8px"}
    assert widget_module.FRAME_STYLE == look
    assert table_widget("Summary", {"Station": "ST3"}).style == look


def test_same_call_twice_builds_the_same_table_and_leaves_the_values_as_they_were():
    values = {"Station": "ST3", "Files": 1204, "Note": None}
    first = read_tree(table_widget("Summary", values))
    second = read_tree(table_widget("Summary", values))
    assert first == second
    assert values == {"Station": "ST3", "Files": 1204, "Note": None}


def test_table_is_sent_to_the_browser_as_part_of_the_layout_of_an_app():
    link = html.A("open", href="/report")
    pairs = [("Day", datetime.date(2024, 10, 6)), ("Files", 1204), ("Note", None), ("Report", link)]
    shown = [("Day", "2024-10-06"), ("Files", "1204"), ("Note", MISSING_TEXT), ("Report", "open")]
    app = Dash(__name__)
    app.layout = html.Div(table_widget("Summary", pairs))
    answer = app.server.test_client().get("/_dash-layout")
    assert answer.status_code == 200
    assert list_rows(answer.get_json()) == shown


def test_example_app_shows_the_example_table_and_importing_the_file_builds_no_app():
    assert not any(isinstance(value, Dash) for value in vars(widget_module).values())
    tree = build_app().server.test_client().get("/_dash-layout").get_json()
    assert read_headings(tree) == [EXAMPLE_HEADING]
    assert [name for name, _ in list_rows(tree)] == list(EXAMPLE_VALUES)
