"""Tests for search_table: the search, and the page that tries it."""

import ast
import datetime
import decimal
import json
import os
import re
import shutil
import subprocess
import sys
import types
import warnings

import numpy as np
import pandas as pd
import pytest

import dash_bootstrap_components as dbc
from dash import Dash, html

import search_table as search_page
from date_calendar import calendar_widget, get_dates_id
from search_table import APP_NAME, COLUMNS, PAGE_SIZE, build_app, build_results, describe_count, list_rows, search_table

DAYS = [f"2024-10-{day:02d}" for day in range(1, 31)]
PNS, STS, SLS = [f"PN{n}" for n in range(8)], [f"ST{n}" for n in range(5)], [f"SL{n}" for n in range(5)]
CTS = ["Alpha", "Apex", "Beta", "Gamma", None]


def build_table(kind="dates and categories"):
    """Build a made-up table with one row per PN, ST, SL and day.

    Args:
        kind (str): "text" for text columns, or "dates and categories".
    Returns:
        pandas.DataFrame: 6,000 rows in the order PN, ST, day, SL.
    """
    random = np.random.default_rng(7)
    rows = [(day, pn, st, sl) for pn in PNS for st in STS for day in DAYS for sl in SLS]
    table = pd.DataFrame(rows, columns=[COLUMNS["date"], COLUMNS["pn"], COLUMNS["st"], COLUMNS["sl"]])
    table[COLUMNS["ct"]] = pd.Series(random.choice(len(CTS), len(table))).map(dict(enumerate(CTS)))
    table[COLUMNS["anomalous"]] = random.random(len(table)) < 0.2
    table[COLUMNS["n"]] = pd.Series(random.choice([1.0, 0.0, np.nan], len(table)))
    table["value"] = random.integers(0, 40, len(table))
    if kind == "dates and categories":
        table[COLUMNS["date"]] = pd.to_datetime(table[COLUMNS["date"]])
        for name in ["pn", "st", "sl", "ct"]:
            table[COLUMNS[name]] = table[COLUMNS[name]].astype("category")
    return table


def search_by_copy(table, sl, st, ct, pn, sort, a_search, n_search, dates):
    """Search a table of text the plain way: copy all of it, then filter step by step."""
    work = table.copy()
    for name, values in [("sl", sl), ("st", st), ("pn", pn), ("date", dates)]:
        if values:
            work = work[work[COLUMNS[name]].isin(values)]
    if ct:
        work = work[work[COLUMNS["ct"]].str[0] == ct]
    if a_search:
        work = work[work[COLUMNS["anomalous"]] == True]  # noqa: E712
    if n_search:
        work = work[work[COLUMNS["n"]] == 1]
    return work.sort_values(sort, kind="stable") if sort else work


def pick_filters(random):
    """Pick a random set of filters, each of which may have no content."""
    def pick(values, most):
        count = int(random.integers(0, most + 1))
        return [str(value) for value in random.choice(values, count, replace=False)]

    empty = [None, [], ""][int(random.integers(0, 3))]
    return {
        "sl": pick(SLS, 3) or empty, "st": pick(STS, 3) or empty, "pn": pick(PNS, 4) or empty,
        "ct": [None, "", "A", "B", "G", "Z"][int(random.integers(0, 6))],
        "sort": [None, "value", COLUMNS["st"], COLUMNS["date"]][int(random.integers(0, 4))],
        "a_search": bool(random.integers(0, 2)), "n_search": bool(random.integers(0, 2)),
        "dates": pick(DAYS + ["2031-01-01"], 12) or empty,
    }


@pytest.mark.parametrize("kind", ["text", "dates and categories"])
def test_search_finds_the_rows_that_a_copy_filtered_step_by_step_finds(kind):
    table, text = build_table(kind), build_table("text")
    random = np.random.default_rng(3)
    sizes = []
    for _ in range(150):
        filters = pick_filters(random)
        rows, count = search_table(table, max_rows=None, **filters)
        expected = search_by_copy(text, **filters)
        assert list(rows.index) == list(expected.index), filters
        assert count == len(expected)
        sizes.append(count)
    assert min(sizes) == 0 and max(sizes) > 300 and len(set(sizes)) > 40


@pytest.mark.parametrize("empty", [None, [], "", False, ()])
def test_filter_without_content_is_skipped(empty):
    table = build_table()
    rows, count = search_table(table, sl=empty, st=empty, ct=empty, pn=empty, sort=empty, dates=empty, max_rows=None)
    assert count == len(table)
    assert list(rows.index) == list(table.index)


def test_one_value_as_a_string_works_like_a_list_of_one():
    table = build_table()
    as_text = search_table(table, sl="SL1", st="ST2", pn="PN3")[0]
    as_lists = search_table(table, sl=["SL1"], st=["ST2"], pn=["PN3"])[0]
    assert len(as_text) == len(DAYS)
    assert as_text.equals(as_lists)


@pytest.mark.parametrize("kind", ["text", "dates and categories"])
def test_ct_keeps_the_rows_whose_ct_starts_with_the_letter(kind):
    table = build_table(kind)
    rows, count = search_table(table, ct="A", max_rows=None)
    assert sorted(set(rows[COLUMNS["ct"]])) == ["Alpha", "Apex"]
    assert count == int(table[COLUMNS["ct"]].isin(["Alpha", "Apex"]).sum())
    assert search_table(table, ct="Z")[1] == 0


TRUE_AND_FALSE = [[True, False, True, False], [1, 0, 3, 0], [1.0, np.nan, 2.0, 0.0], [True, None, True, False]]


@pytest.mark.parametrize("values", TRUE_AND_FALSE)
def test_a_search_and_n_search_keep_the_rows_that_are_true_and_count_missing_as_false(values):
    table = build_table().head(4).copy()
    table[COLUMNS["anomalous"]] = values
    table[COLUMNS["n"]] = values
    assert list(search_table(table, a_search=True)[0].index) == [0, 2]
    assert list(search_table(table, n_search=True)[0].index) == [0, 2]
    assert search_table(table, a_search=False, n_search=False)[1] == 4


def test_missing_values_in_a_column_of_nullable_booleans_count_as_false():
    table = build_table().head(4).copy()
    table[COLUMNS["n"]] = pd.array([True, None, True, False], dtype="boolean")
    assert list(search_table(table, n_search=True)[0].index) == [0, 2]


@pytest.mark.parametrize("kind", ["text", "dates and categories"])
def test_dates_from_the_calendar_match_a_column_of_dates_or_of_text(kind):
    table = build_table(kind)
    dates = ["2024-10-03", "2024-10-01", "2031-01-01"]
    rows, count = search_table(table, dates=dates, sort=COLUMNS["date"], max_rows=None)
    assert count == 2 * len(PNS) * len(STS) * len(SLS)
    assert sorted({row[COLUMNS["date"]] for row in list_rows(rows)}) == ["2024-10-01", "2024-10-03"]
    assert search_table(table, dates=["2031-01-01"])[1] == 0


def test_rows_are_sorted_by_the_column_lowest_first_and_keep_their_order_within_it():
    table = build_table()
    rows = search_table(table, pn=["PN1"], sort="value", max_rows=None)[0]
    assert list(rows["value"]) == sorted(rows["value"])
    for _, same in rows.groupby("value"):
        assert list(same.index) == sorted(same.index)
    unsorted = search_table(table, pn=["PN1"], max_rows=None)[0]
    assert list(unsorted.index) == list(table.index[table[COLUMNS["pn"]] == "PN1"])


def test_rows_are_cut_off_after_max_rows_and_the_count_is_of_all_that_matched():
    table = build_table()
    rows, count = search_table(table, st=["ST0"], sort="value", max_rows=25)
    every, _ = search_table(table, st=["ST0"], sort="value", max_rows=None)
    assert count == len(every) == len(table) // len(STS)
    assert rows.equals(every.head(25))
    assert len(search_table(table)[0]) == 5000 and search_table(table)[1] == len(table)


def test_search_leaves_the_table_unchanged_and_its_result_can_be_changed_freely():
    table = build_table()
    before = table.copy()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        searches = [{}, {"max_rows": None}, {"pn": ["PN2"]}, {"dates": DAYS[:3], "sort": "value"}]
        for filters in searches + [{"ct": "B", "a_search": True}]:
            rows, _ = search_table(table, **filters)
            rows["value"] = -1
            rows.loc[rows.index[0], COLUMNS["st"]] = "ST4"
            rows.iloc[0, rows.columns.get_loc(COLUMNS["anomalous"])] = True
            del rows[COLUMNS["sl"]]
    assert table.equals(before)
    assert list(table.columns) == list(before.columns)


def test_unknown_sort_column_is_an_error():
    with pytest.raises(KeyError):
        search_table(build_table(), sort="no such column")


@pytest.mark.parametrize("shown, count, text", [
    (0, 0, "No rows match this search."),
    (1, 1, "1 row"),
    (324, 324, "324 rows"),
    (5000, 135000, "Showing the first 5,000 of 135,000 rows"),
])
def test_heading_says_how_many_rows_matched_and_how_many_are_shown(shown, count, text):
    assert describe_count(shown, count) == text


@pytest.mark.parametrize("kind", ["text", "dates and categories"])
def test_rows_are_listed_as_dictionaries_with_dates_as_text(kind):
    table = build_table(kind)
    rows = search_table(table, pn=["PN0"], st=["ST0"], sl=["SL0"], dates=["2024-10-05"])[0]
    listed = list_rows(rows)
    assert len(listed) == 1 and list(listed[0]) == list(table.columns)
    assert (listed[0][COLUMNS["date"]], listed[0][COLUMNS["pn"]]) == ("2024-10-05", "PN0")
    assert json.loads(json.dumps(listed, default=str))[0]["value"] == int(rows["value"].iloc[0])
    assert list_rows(rows.head(0)) == []


WEEK = ["2024-10-06", "2024-10-07", "2024-10-08", "2024-10-09", "2024-10-10", "2024-10-11", "2024-10-12"]
FILTERS = ["SL", "ST", "CT", "PN", "sort", "a_search", "n_search"]
PAGE_DAYS = [f"{day:%Y-%m-%d}" for day in pd.date_range("2024-07-01", "2024-10-24")]
IMPORT_SCRIPT = """
import json
import sys

from dash import Dash, html

sys.path.insert(0, sys.argv[1])
built = []
build = Dash.__init__


def count_app(self, *values, **options):
    built.append(self)
    build(self, *values, **options)


Dash.__init__ = count_app
import search_table

apps_built_by_the_import = len(built)
host = Dash("host")
host.layout = html.Div(id="page")
callbacks = host.server.test_client().get("/_dash-dependencies").get_json()
outputs = [str(callback["output"]) for callback in callbacks]
print(json.dumps({"apps_built_by_the_import": apps_built_by_the_import, "outputs": outputs}))
"""
RUN_SCRIPT = """
import io
import json
import os
import runpy
import sys

from dash import Dash

sys.path.insert(0, sys.argv[1])
ran = []
Dash.run = lambda self, **options: ran.append({"callbacks": len(self.callback_map), "options": options})
printed, sys.stdout = sys.stdout, io.StringIO()
runpy.run_path(os.path.join(sys.argv[1], "search_table.py"), run_name="__main__")
printed, sys.stdout = sys.stdout.getvalue(), printed
print(json.dumps({"ran": ran, "printed": printed.splitlines()}))
"""


@pytest.fixture(scope="module")
def app():
    """Build the app of the page once for the tests that ask it."""
    return build_app()


def ask(app, output, inputs, changed, states=()):
    """Ask the app to run one callback, as the browser does.

    Args:
        app (dash.Dash): App of the page.
        output (str): Part of the name of the callback's output.
        inputs (list of tuple): Id, property and value of each Input.
        changed (str): Id and property of the Input that changed.
        states (list of tuple): Id, property and value of each State.
    Returns:
        flask.Response: What the app answered.
    """
    name = next(key for key in app.callback_map if output in key)
    parts = [part.rsplit(".", 1) for part in name.strip(".").split("...")]
    outputs = [{"id": one, "property": prop} for one, prop in parts]
    request = {
        "output": name, "outputs": outputs if len(outputs) > 1 else outputs[0], "changedPropIds": [changed],
        "inputs": [{"id": one, "property": prop, "value": value} for one, prop, value in inputs],
        "state": [{"id": one, "property": prop, "value": value} for one, prop, value in states],
    }
    return app.server.test_client().post("/_dash-update-component", json=request)


def read_text(part):
    """Read the text that a component shows, whether it is built here or comes in an answer of the app."""
    if hasattr(part, "to_plotly_json"):
        return read_text(getattr(part, "children", None))
    if isinstance(part, dict):
        return read_text(part["props"].get("children"))
    if isinstance(part, list):
        return "".join(read_text(one) for one in part)
    return "" if part is None else str(part)


def show_search(app, dates, **chosen):
    """Press Search with the given dates and filters, and read what the page then shows.

    Args:
        app (dash.Dash): App of the page.
        dates (list of str): Dates selected in the calendar.
        **chosen: Value of each filter that is set, by the name in FILTERS.
    Returns:
        dict: The "summary" as the text of each filter and whether it is
            gray, the "heading", the "note" and the "error" as text, and the
            "table" as the properties of the DataTable. What is not shown is
            None.
    """
    states = [(f"{APP_NAME}-{name}", "value", chosen.get(name)) for name in FILTERS]
    states.append((get_dates_id(APP_NAME), "data", dates))
    button = f"{APP_NAME}-search_button"
    answer = ask(app, "search_results", [(button, "n_clicks", 1)], f"{button}.n_clicks", states).get_json()["response"]
    parts = {part["props"].get("id"): part for part in answer[f"{APP_NAME}-search_results"]["children"]}
    shown = {name: read_text(parts[f"{APP_NAME}-{name}"]) if f"{APP_NAME}-{name}" in parts else None
             for name in ["heading", "note", "error"]}
    shown["table"] = parts[f"{APP_NAME}-table"]["props"] if f"{APP_NAME}-table" in parts else None
    summary = answer.get(f"{APP_NAME}-searched", {}).get("children")
    gray = search_page.UNSET_COLOR
    shown["summary"] = summary and [
        (read_text(line), (line["props"].get("style") or {}).get("color") == gray) for line in summary
    ]
    return shown


def run_search(app, dates, **chosen):
    """Press Search with the given dates and filters, and return the heading and the table."""
    shown = show_search(app, dates, **chosen)
    return shown["heading"], shown["table"]


def click_cell(app, row_id, column_id, closed_by=None, is_open=False):
    """Click a cell of the table of results, or close the window, and return the answer.

    Args:
        app (dash.Dash): App of the page.
        row_id (int or str): Id of the row of the cell.
        column_id (str): Id of the column of the cell.
        closed_by (str, optional): "button" when the Close button is what
            was clicked, and "window" when the window closed itself, as it
            does for its cross, a click outside it and the Escape key.
        is_open (bool): What the window reports about being open.
    Returns:
        flask.Response: What the app answered.
    """
    cell = {"row": 0, "column": 0, "row_id": row_id, "column_id": column_id}
    window = f"{APP_NAME}-window"
    inputs = [(f"{APP_NAME}-table", "active_cell", cell), (f"{APP_NAME}-close", "n_clicks", 1 if closed_by else None),
              (window, "is_open", is_open)]
    changed = {None: f"{APP_NAME}-table.active_cell", "button": f"{APP_NAME}-close.n_clicks"}
    return ask(app, "window", inputs, changed.get(closed_by, f"{window}.is_open"))


def list_components(component):
    """List a component and every component inside it."""
    children = getattr(component, "children", None)
    nested = children if isinstance(children, (list, tuple)) else [children]
    inside = [found for child in nested if hasattr(child, "to_plotly_json") for found in list_components(child)]
    return [component] + inside


def find_component(layout, component_id):
    """Find the component of a layout that has an id."""
    return next(one for one in list_components(layout) if getattr(one, "id", None) == component_id)


def change_table(kind):
    """Build the made-up table of the page in the form that a table from elsewhere may have.

    Args:
        kind (str): "dates and categories" for the table as the page makes it. "dates and text" has the PN, ST,
            SL and CT columns as text, and "text" has the dates as text too. Both have rows whose labels are
            not their positions.
    Returns:
        pandas.DataFrame: The table.
    """
    table = search_page.build_table()
    if kind == "dates and categories":
        return table
    for name in ["pn", "st", "sl", "ct"]:
        table[COLUMNS[name]] = table[COLUMNS[name]].astype(str)
    if kind == "text":
        table[COLUMNS["date"]] = table[COLUMNS["date"]].dt.strftime("%Y-%m-%d")
    table.index = [f"row {number}" for number in reversed(range(len(table)))]
    return table


def run_python(script):
    """Run a script in a Python process of its own, and return the last line that it printed, read as JSON."""
    folder = os.path.dirname(os.path.abspath(__file__))
    options = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "encoding": "utf-8", "timeout": 120}
    finished = subprocess.run([sys.executable, "-c", script, folder], **options)
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout.splitlines()[-1])


def test_made_up_table_has_dates_and_categories_and_is_the_table_that_is_searched():
    table = search_page.build_table()
    assert len(table) == 6 * 4 * 116 * 3
    assert pd.api.types.is_datetime64_any_dtype(table[COLUMNS["date"]])
    assert all(isinstance(table[COLUMNS[name]].dtype, pd.CategoricalDtype) for name in ["pn", "st", "sl", "ct"])
    assert search_page.sumdf.equals(table)


def test_results_have_a_view_column_an_id_per_row_and_one_page_of_rows_at_a_time():
    table = search_page.build_table()
    rows, _ = search_table(table, dates=WEEK, sort="value")
    results = build_results(rows)
    assert results.page_size == PAGE_SIZE
    assert [column["id"] for column in results.columns] == ["view", *table.columns]
    assert [row["id"] for row in results.data] == list(rows.index)
    assert {row["view"] for row in results.data} == {"View"}
    assert {row[COLUMNS["date"]] for row in results.data} == set(WEEK)
    assert {row[COLUMNS["anomalous"]] for row in results.data} == {"yes", "no"}
    json.dumps(results.data)
    assert build_results(rows.head(0)).data == []


def test_n_column_shows_the_icon_where_n_is_true_and_nothing_where_it_is_not():
    table = search_page.build_table()
    rows, _ = search_table(table, dates=WEEK)
    results = build_results(rows)
    shown = [row[COLUMNS["n"]] for row in results.data]
    assert shown == [search_page.N_ICON if is_true else "" for is_true in rows[COLUMNS["n"]]]
    assert set(shown) == {search_page.N_ICON, ""} and len(search_page.N_ICON) == 1
    assert results.style_cell_conditional == [{"if": {"column_id": COLUMNS["n"]}, "textAlign": "center"}]


@pytest.mark.parametrize("values", TRUE_AND_FALSE)
def test_results_show_a_row_as_anomalous_and_n_as_true_in_the_way_that_the_search_keeps_it(values):
    rows = search_page.build_table().head(4).copy()
    rows[COLUMNS["anomalous"]] = values
    rows[COLUMNS["n"]] = values
    data = build_results(rows).data
    assert [row[COLUMNS["anomalous"]] for row in data] == ["yes", "no", "yes", "no"]
    assert [row[COLUMNS["n"]] for row in data] == [search_page.N_ICON, "", search_page.N_ICON, ""]
    kept = list(search_table(rows, a_search=True, n_search=True)[0].index)
    assert [row["id"] for row in data if row[COLUMNS["anomalous"]] == "yes"] == kept == [0, 2]


def test_rows_are_green_and_anomalous_rows_are_red_by_one_rule_for_the_whole_table():
    results = build_results(search_table(search_page.build_table(), dates=WEEK)[0])
    rules = [rule for rule in results.style_data_conditional if "filter_query" in rule["if"]]
    color = search_page.ANOMALOUS_COLOR
    assert len(results.style_data_conditional) == 2
    assert rules == [{"if": {"filter_query": "{row_is_anomalous} = 1"}, "backgroundColor": color}]
    assert results.style_data == {"backgroundColor": search_page.NORMAL_COLOR}
    assert not any("backgroundColor" in rule for rule in results.style_data_conditional if rule not in rules)
    red, green, blue = (int(search_page.NORMAL_COLOR[place:place + 2], 16) for place in (1, 3, 5))
    assert green > red and green > blue
    red, green, blue = (int(color[place:place + 2], 16) for place in (1, 3, 5))
    assert red > green and red > blue
    assert search_page.ROW_FLAG == "row_is_anomalous" not in [column["id"] for column in results.columns]
    flags = {(row["row_is_anomalous"], row[COLUMNS["anomalous"]]) for row in results.data}
    assert flags == {(1, "yes"), (0, "no")}


def test_search_button_shows_the_heading_and_the_table(app):
    heading, table = run_search(app, WEEK)
    assert heading == "504 rows"
    assert len(table["data"]) == 504 and table["page_size"] == PAGE_SIZE
    chosen = {"PN": ["PN1"], "ST": ["ST2", "ST3"], "SL": ["SL0"], "CT": "A", "n_search": ["on"], "sort": "value"}
    heading, table = run_search(app, WEEK, **chosen)
    found = search_table(search_page.sumdf, ["SL0"], ["ST2", "ST3"], "A", ["PN1"], "value", False, True, WEEK)[0]
    assert 1 < len(found) < 14
    assert heading == describe_count(len(found), len(found))
    assert [row["id"] for row in table["data"]] == list(found.index)
    assert run_search(app, None)[0] == "Showing the first 5,000 of 8,352 rows"
    nothing = show_search(app, ["2031-01-01"])
    assert (nothing["heading"], nothing["table"], nothing["error"]) == ("No rows match this search.", None, None)
    assert re.fullmatch(r"Searched 8,352 rows in \d+\.\d\d s\.", nothing["note"])


def test_click_on_view_opens_the_window_with_that_row(app):
    answer = click_cell(app, 300, "view").get_json()["response"]
    assert answer[f"{APP_NAME}-window"] == {"is_open": True}
    row = search_page.sumdf.loc[300]
    day = f"{row[COLUMNS['date']]:%Y-%m-%d}"
    title = f"{row[COLUMNS['pn']]} / {row[COLUMNS['st']]} / {row[COLUMNS['sl']]} / {day}"
    assert answer[f"{APP_NAME}-title"] == {"children": title}
    lines = [read_text(part) for part in answer[f"{APP_NAME}-row"]["children"]]
    assert lines[0] == f"date: {day}" and len(lines) == len(search_page.sumdf.columns)
    assert f"PN: {row[COLUMNS['pn']]}" in lines and f"value: {row['value']}" in lines
    assert f"anomalous: {row['anomalous']}" in lines and f"{APP_NAME}-table" not in answer


def test_window_is_a_standard_dbc_modal_that_is_built_in_one_place(app):
    window = search_page.build_window()
    assert type(window).__module__.startswith("dash_bootstrap_components") and type(window).__name__ == "Modal"
    assert (window.id, window.is_open, window.size) == (f"{APP_NAME}-window", False, search_page.WINDOW_SIZE)
    assert window.scrollable is True and window.centered is True
    header, body, footer = window.children
    assert [type(part).__name__ for part in window.children] == ["ModalHeader", "ModalBody", "ModalFooter"]
    assert type(header.children).__name__ == "ModalTitle" and header.children.id == f"{APP_NAME}-title"
    assert body.id == f"{APP_NAME}-row"
    assert (type(footer.children).__name__, footer.children.id) == ("Button", f"{APP_NAME}-close")
    held = [one for one in list_components(app.layout) if getattr(one, "id", None) == f"{APP_NAME}-window"]
    assert len(held) == 1 and type(held[0]).__name__ == "Modal"


def test_window_shows_what_its_content_function_returns(app, monkeypatch):
    seen = []

    def build_other_content(row):
        seen.append(row)
        line = f"{row[COLUMNS['pn']]} on {row[COLUMNS['date']]:%d %B %Y}"
        return "Other title", [html.H5("Other content"), html.Div(line)]

    monkeypatch.setattr(search_page, "build_window_content", build_other_content)
    answer = click_cell(app, 300, "view").get_json()["response"]
    row = search_page.sumdf.loc[300]
    assert answer[f"{APP_NAME}-title"] == {"children": "Other title"}
    texts = [read_text(part) for part in answer[f"{APP_NAME}-row"]["children"]]
    assert texts == ["Other content", f"{row[COLUMNS['pn']]} on {row[COLUMNS['date']]:%d %B %Y}"]
    assert len(seen) == 1 and isinstance(seen[0], pd.Series) and seen[0].equals(row)
    assert isinstance(seen[0][COLUMNS["date"]], pd.Timestamp) and seen[0][COLUMNS["anomalous"]] in (True, False)


def build_labelled_rows(labels):
    """Build a small table whose rows have the given labels, with the position of each row as its value."""
    return pd.DataFrame({"value": range(len(labels))}, index=labels)


@pytest.mark.parametrize("row_id", [345563, "345563", " 345563 ", 345563.0, np.int64(345563)])
def test_row_with_numbered_labels_is_found_by_its_number_and_by_the_text_of_its_number(row_id):
    table = build_labelled_rows(np.array([345560, 345563, 345570]))
    row = search_page.find_row(table, row_id)
    assert isinstance(row, pd.Series) and row["value"] == 1


@pytest.mark.parametrize("row_id", ["345563", 345563, np.int64(345563)])
def test_row_with_text_labels_is_found_by_its_text_and_by_the_number_that_its_text_shows(row_id):
    table = build_labelled_rows(["345560", "345563", "row 7"])
    row = search_page.find_row(table, row_id)
    assert isinstance(row, pd.Series) and row["value"] == 1


@pytest.mark.parametrize("row_id", [
    345564, "345564", 1.5, "1.5", "1.0", "1e0", "row", "", None, True, 10 ** 30, [1], float("nan"), float("inf"),
])
def test_row_that_a_numbered_table_does_not_have_is_refused_in_plain_words_and_never_taken_for_another_row(row_id):
    table = build_labelled_rows(np.array([0, 1, 2, 345563]))
    with pytest.raises(search_page.RowError) as refused:
        search_page.find_row(table, row_id)
    assert isinstance(refused.value, KeyError)
    assert str(refused.value) == (
        f"No row of the table has the label {row_id!r}, which is the id of the row whose View was clicked. "
        "The labels of the rows are whole numbers."
    )


@pytest.mark.parametrize("row_id", ["345564", 7, 345563.0, None])
def test_row_that_a_table_with_text_labels_does_not_have_is_refused_in_plain_words(row_id):
    table = build_labelled_rows(["345560", "345563", "row 7"])
    with pytest.raises(search_page.RowError, match="The labels of the rows are text") as refused:
        search_page.find_row(table, row_id)
    assert repr(row_id) in str(refused.value)


@pytest.mark.parametrize("row_id", ["300", " 300 ", 300.0])
def test_click_on_view_opens_the_row_whether_its_id_comes_back_as_a_number_or_as_its_text(app, row_id):
    by_number = click_cell(app, 300, "view").get_json()["response"]
    answer = click_cell(app, row_id, "view").get_json()["response"]
    assert answer[f"{APP_NAME}-window"] == {"is_open": True}
    assert answer == by_number


def test_page_opens_a_row_of_a_table_with_numbered_rows_when_the_id_comes_back_as_text(monkeypatch):
    table = search_page.build_table()
    table.index = np.arange(len(table)) * 7 + 345000
    monkeypatch.setattr(search_page, "sumdf", table)
    app = build_app()
    ids = [row["id"] for row in run_search(app, WEEK)[1]["data"]]
    assert len(ids) > 5 and all(type(one) is int and one in table.index for one in ids)
    by_number = click_cell(app, ids[1], "view").get_json()["response"]
    by_text = click_cell(app, str(ids[1]), "view").get_json()["response"]
    assert by_text == by_number and by_text[f"{APP_NAME}-window"] == {"is_open": True}
    lines = [read_text(part) for part in by_text[f"{APP_NAME}-row"]["children"]]
    assert f"value: {table.loc[ids[1], 'value']}" in lines and len(lines) == len(table.columns)


def test_click_on_another_column_opens_nothing(app):
    answer = click_cell(app, 300, COLUMNS["pn"])
    assert answer.status_code == 204 or answer.get_json()["response"] == {}


@pytest.mark.parametrize("closed_by, is_open", [("button", True), ("window", False)])
def test_window_closes_and_the_cell_is_unselected_however_the_window_was_closed(app, closed_by, is_open):
    answer = click_cell(app, 300, "view", closed_by=closed_by, is_open=is_open).get_json()["response"]
    assert answer == {
        f"{APP_NAME}-window": {"is_open": False},
        f"{APP_NAME}-table": {"active_cell": None, "selected_cells": []},
    }


def test_window_that_reports_that_it_is_open_changes_nothing(app):
    answer = click_cell(app, 300, "view", closed_by="window", is_open=True)
    assert answer.status_code == 204 or answer.get_json()["response"] == {}


def test_page_needs_no_setting_of_the_app_because_every_part_of_a_callback_is_on_the_page_from_the_start(app):
    assert not app.config.suppress_callback_exceptions
    on_page = {one.id for one in list_components(app.layout) if isinstance(getattr(one, "id", None), str)}
    used = set()
    for callback in app.server.test_client().get("/_dash-dependencies").get_json():
        parts = callback["inputs"] + callback["state"]
        used.update(part["id"] for part in parts if not part["id"].startswith("{"))
        used.update(name.rsplit(".", 1)[0] for name in callback["output"].strip(".").split("...") if "{" not in name)
    names = ["searched", "search_results", "search_button", "window", "title", "row", "table", "close", *FILTERS]
    assert used == {f"{APP_NAME}-{name}" for name in names}
    assert used <= on_page


def test_page_on_its_own_loads_the_bootstrap_style_sheet_that_dbc_needs(app):
    assert app.config.external_stylesheets == [dbc.themes.BOOTSTRAP]
    served = app.server.test_client().get("/").get_data(as_text=True)
    assert f'href="{dbc.themes.BOOTSTRAP}"' in served and dbc.themes.BOOTSTRAP.endswith("bootstrap.min.css")


def test_page_can_be_put_into_an_app_that_exists():
    host = Dash("host")
    host.layout = html.Div([html.H1("A site"), html.Div(search_page.build_layout(), id="page")])
    search_page.connect_callbacks(host)
    assert len(host.callback_map) == 2
    heading, table = run_search(host, WEEK)
    assert heading == "504 rows" and len(table["data"]) == 504
    answer = click_cell(host, table["data"][3]["id"], "view").get_json()["response"]
    assert answer[f"{APP_NAME}-window"] == {"is_open": True} and answer[f"{APP_NAME}-title"]["children"]


def test_every_id_of_the_page_holds_the_name_of_the_app(app):
    ids = [one.id for one in list_components(app.layout) if getattr(one, "id", None)]
    assert len(ids) == 22 and len({json.dumps(one, sort_keys=True) for one in ids}) == 22
    assert all(APP_NAME in json.dumps(one) for one in ids)


@pytest.mark.parametrize("kind", ["dates and categories", "dates and text", "text"])
def test_page_reads_its_filters_its_days_and_its_sort_choices_from_the_table(kind, monkeypatch):
    table = change_table(kind)
    calls = []

    def record_calendar(*values, **options):
        calls.append((values, options))
        return calendar_widget(*values, **options)

    monkeypatch.setattr(search_page, "sumdf", table)
    monkeypatch.setattr(search_page, "calendar_widget", record_calendar)
    layout = search_page.build_layout()
    choices = {}
    for name in ["SL", "ST", "PN", "CT", "sort"]:
        choices[name] = [option["value"] for option in find_component(layout, f"{APP_NAME}-{name}").options]
    assert choices == {
        "SL": ["SL0", "SL1", "SL2"], "ST": ["ST0", "ST1", "ST2", "ST3"], "PN": [f"PN{number}" for number in range(6)],
        "CT": ["A", "B", "G"], "sort": list(table.columns),
    }
    options = {"name": APP_NAME, "style": search_page.CALENDAR_STYLE}
    assert calls == [((None, None, None, None, None, PAGE_DAYS), options)]


@pytest.mark.parametrize("kind", ["dates and text", "text"])
def test_page_searches_a_table_of_text_whose_rows_have_other_labels_than_their_positions(kind, monkeypatch):
    table = change_table(kind)
    monkeypatch.setattr(search_page, "sumdf", table)
    app = build_app()
    chosen = {"PN": ["PN1"], "ST": ["ST2", "ST3"], "CT": "A", "n_search": ["on"], "sort": "value"}
    heading, results = run_search(app, WEEK, **chosen)
    made = search_page.build_table()
    expected = search_table(made, None, ["ST2", "ST3"], "A", ["PN1"], "value", False, True, WEEK)[0]
    assert len(expected) > 5 and heading == describe_count(len(expected), len(expected))
    ids = [row["id"] for row in results["data"]]
    assert ids == [table.index[position] for position in expected.index]
    answer = click_cell(app, ids[1], "view").get_json()["response"]
    lines = [read_text(part) for part in answer[f"{APP_NAME}-row"]["children"]]
    row = expected.iloc[1]
    assert lines[:2] == [f"date: {row[COLUMNS['date']]:%Y-%m-%d}", f"PN: {row[COLUMNS['pn']]}"]
    assert f"SL: {row[COLUMNS['sl']]}" in lines and f"value: {row['value']}" in lines


def test_table_whose_rows_share_a_label_is_refused(monkeypatch):
    table = search_page.build_table()
    monkeypatch.setattr(search_page, "sumdf", pd.concat([table.head(3), table.head(3)]))
    with pytest.raises(ValueError, match="reset_index"):
        build_app()


RENAMED = {"PN0": "A100", "PN1": "A250", "PN2": "B300", "PN3": "C410", "PN4": "7Z10", "PN5": "a777"}
SPOILED = [
    ("days in another form", ['"date": "date" is in COLUMNS', "holds '07/01/2024'.", "pandas.to_datetime"]),
    ("days as date values", ["holds datetime.date(2024, 7, 1).", "pandas.to_datetime"]),
    ("times of day", ['"date": "date" is in COLUMNS', "holds times of day.", "dt.normalize()"]),
    ("time zone", ["holds dates with a time zone.", "dt.tz_localize(None)"]),
    ("ct as numbers", ['"ct": "CT" is in COLUMNS', "holds 0.", "the column must hold text"]),
    ("anomalous as text", ['"anomalous": "anomalous" is in COLUMNS', "holds 'no'.", "True and False"]),
    ("n as text", ['"n": "N" is in COLUMNS', "holds 'x'.", "numbers where 0 is false"]),
    ("labels twice", ["no two rows may share one", "reset_index(drop=True)"]),
    ("labels as fractions", ["must be whole numbers or text", "reset_index(drop=True)"]),
    ("column named id", ['The table has a column named "id".']),
    ("column named view", ['The table has a column named "view".']),
]


def spoil_table(kind):
    """Build the made-up table of the page with one thing that does not fit COLUMNS.

    Args:
        kind (str): What does not fit, as named in SPOILED.
    Returns:
        pandas.DataFrame: The table.
    """
    table = search_page.build_table()
    day = table[COLUMNS["date"]]
    changes = {
        "days in another form": lambda: table.assign(**{COLUMNS["date"]: day.dt.strftime("%m/%d/%Y")}),
        "days as date values": lambda: table.assign(**{COLUMNS["date"]: [one.date() for one in day]}),
        "times of day": lambda: table.assign(**{COLUMNS["date"]: day + pd.Timedelta(hours=5)}),
        "time zone": lambda: table.assign(**{COLUMNS["date"]: day.dt.tz_localize("UTC")}),
        "ct as numbers": lambda: table.assign(**{COLUMNS["ct"]: np.arange(len(table))}),
        "anomalous as text": lambda: table.assign(**{COLUMNS["anomalous"]: np.where(table["anomalous"], "yes", "no")}),
        "n as text": lambda: table.assign(**{COLUMNS["n"]: "x"}),
        "labels twice": lambda: pd.concat([table.head(3), table.head(3)]),
        "labels as fractions": lambda: table.set_index(table.index + 0.5),
        "column named id": lambda: table.assign(id=1),
        "column named view": lambda: table.assign(view="x"),
    }
    return changes[kind]()


def test_columns_keep_their_own_names_on_the_left():
    search_page.check_names(COLUMNS)
    search_page.check_names(dict(COLUMNS, note="an entry of the app's own"))
    renamed = {("PN" if name == "pn" else name): column for name, column in COLUMNS.items()}
    with pytest.raises(ValueError) as caught:
        search_page.check_names(renamed)
    message = str(caught.value)
    assert 'Missing: "pn". Not one of them: "PN".' in message and '"pn": "your column"' in message
    assert all(f'"{name}"' in message for name in search_page.NAMES)
    swapped = {column: name for name, column in COLUMNS.items()}
    with pytest.raises(ValueError, match='Missing: "sl", "st", "pn", "ct", "n". Not one of them: "SL", "ST", "PN"'):
        search_page.check_names(swapped)
    without = {name: column for name, column in COLUMNS.items() if name != "ct"}
    with pytest.raises(ValueError, match='Missing: "ct". The name of a column'):
        search_page.check_names(without)


@pytest.mark.parametrize("wrong", [["date", "SL"], None, "PN", ("pn", "PN")])
def test_columns_that_are_not_a_dictionary_are_refused(wrong):
    with pytest.raises(ValueError, match="must be a dictionary"):
        search_page.check_names(wrong)


def test_file_says_which_name_on_the_left_was_changed_when_it_is_imported(tmp_path):
    folder = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(folder, "search_table.py"), encoding="utf-8") as file:
        source = file.read()
    assert source.count('"pn": "PN",') == 1
    (tmp_path / "search_table.py").write_text(source.replace('"pn": "PN",', '"PN": "PN",'), encoding="utf-8")
    shutil.copy(os.path.join(folder, "date_calendar.py"), str(tmp_path))
    options = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "encoding": "utf-8", "timeout": 120}
    finished = subprocess.run([sys.executable, "-c", "import search_table"], cwd=str(tmp_path), **options)
    assert finished.returncode != 0
    assert 'ValueError: COLUMNS must keep these names on the left' in finished.stderr
    assert 'Missing: "pn". Not one of them: "PN".' in finished.stderr


def test_tables_in_every_form_that_the_search_takes_fit_columns():
    for kind in ["dates and categories", "dates and text", "text"]:
        assert search_page.check_table(change_table(kind)) == []
    for kind in ["text", "dates and categories"]:
        assert search_page.check_table(build_table(kind)) == []


@pytest.mark.parametrize("kind, parts", SPOILED)
def test_check_says_in_one_line_what_does_not_fit_and_how_to_change_it(kind, parts):
    problems = search_page.check_table(spoil_table(kind))
    assert len(problems) == 1
    assert all(part in problems[0] for part in parts)


def test_check_names_each_entry_whose_column_the_table_does_not_have(monkeypatch):
    table = search_page.build_table().rename(columns={"ST": "Station"}).drop(columns=["CT"])
    monkeypatch.setitem(COLUMNS, "st", "station ")
    assert search_page.check_table(table) == [
        '"st": "station " is in COLUMNS, but the table has no column named "station ". Did you mean "Station"?',
        '"ct": "CT" is in COLUMNS, but the table has no column named "CT".',
        'The table has these columns: "date", "PN", "Station", "SL", "anomalous", "N", "value".',
    ]


def test_check_refuses_two_columns_of_one_name_and_what_is_not_a_table():
    table = search_page.build_table()
    doubled = pd.concat([table, table[["value"]]], axis=1)
    assert search_page.check_table(doubled)[0] == 'The table has more than one column named "value".'
    assert search_page.check_table({"date": []}) == ["The table must be a pandas.DataFrame, and it is a dict."]


def test_page_does_not_start_with_a_table_that_does_not_fit_and_lists_everything(monkeypatch):
    table = search_page.build_table()
    spoiled = pd.concat([table.head(3), table.head(3)]).assign(**{COLUMNS["anomalous"]: "yes"})
    monkeypatch.setattr(search_page, "sumdf", spoiled)
    with pytest.raises(ValueError) as caught:
        build_app()
    lines = str(caught.value).split("\n")
    assert lines[0] == "The table and COLUMNS do not fit:" and len(lines) == 3
    assert lines[1].startswith('- "anomalous": "anomalous" is in COLUMNS, and that column holds \'yes\'.')
    assert lines[2].startswith("- The labels of the rows") and "reset_index(drop=True)" in lines[2]


def test_search_names_the_entry_of_columns_whose_column_is_missing():
    table = search_page.build_table().drop(columns=[COLUMNS["ct"]])
    with pytest.raises(KeyError) as caught:
        search_table(table, ct="A")
    assert str(caught.value) == (
        '"ct": "CT" is in COLUMNS, but the table has no column named "CT". '
        'The table has these columns: "date", "PN", "ST", "SL", "anomalous", "N", "value".'
    )
    assert search_table(table, pn=["PN1"])[1] == 1392


def test_check_says_that_a_column_is_in_the_index_of_the_table():
    table = search_page.build_table()
    in_index = "It is in the index of the table, which holds the labels of the rows. "
    fix = "Make it a column after loading the table, with reset_index()."
    assert search_page.check_table(table.set_index(["date", "SL"])) == [
        f'"date": "date" is in COLUMNS, but the table has no column named "date". {in_index}{fix}',
        f'"sl": "SL" is in COLUMNS, but the table has no column named "SL". {in_index}{fix}',
        'The table has these columns: "PN", "ST", "CT", "anomalous", "N", "value".',
    ]
    assert search_page.check_table(table.set_index(["date", "SL"]).reset_index()) == []


def test_search_and_page_say_that_a_column_is_in_the_index_of_the_table(monkeypatch):
    table = search_page.build_table().set_index("SL")
    with pytest.raises(KeyError) as caught:
        search_table(table, sl=["SL1"])
    message = str(caught.value)
    assert message.startswith('"sl": "SL" is in COLUMNS, but the table has no column named "SL". It is in the index')
    assert "with reset_index(). The table has these columns: " in message
    assert search_table(table.reset_index(), sl=["SL1"])[1] == 2784
    monkeypatch.setattr(search_page, "sumdf", table)
    for build in [search_page.build_layout, build_app]:
        with pytest.raises(ValueError) as caught:
            build()
        lines = str(caught.value).split("\n")
        assert lines[0] == "The table and COLUMNS do not fit:" and len(lines) == 3
        assert lines[1].startswith('- "sl": "SL" is in COLUMNS') and lines[1].endswith("with reset_index().")


def test_check_says_how_to_number_rows_whose_labels_have_a_name():
    table = search_page.build_table()
    problems = search_page.check_table(table.set_index(table["value"].rename("batch")))
    assert len(problems) == 1 and "no two rows may share one" in problems[0]
    assert problems[0].endswith('The index holds "batch". Make it columns and number the rows, with reset_index().')
    several = table.set_index([table["value"].rename("batch"), table["value"].rename("run")])
    assert 'The index holds "batch", "run".' in search_page.check_table(several)[0]


@pytest.mark.parametrize("kind", ["text", "categories"])
def test_ct_can_be_read_from_the_column_of_pn(kind, monkeypatch):
    monkeypatch.setitem(COLUMNS, "ct", COLUMNS["pn"])
    table = search_page.build_table()
    assert list(table.columns) == ["date", "PN", "ST", "SL", "anomalous", "N", "value"]
    assert sorted(table["PN"].unique()) == [f"PN{number}" for number in range(6)]
    table["PN"] = table["PN"].astype(str).map(RENAMED)
    if kind == "categories":
        table["PN"] = table["PN"].astype("category")
    assert search_page.check_table(table) == []
    for letter, count in [("A", 2784), ("B", 1392), ("C", 1392), ("7", 1392), ("a", 1392), ("Z", 0)]:
        rows, found = search_table(table, ct=letter, max_rows=None)
        assert list(rows.index) == list(table.index[table["PN"].astype(str).str[0] == letter])
        assert found == count
    assert search_table(table, ct="A", pn=["A250", "B300"])[1] == 1392
    monkeypatch.setattr(search_page, "sumdf", table)
    app = build_app()
    choices = [option["value"] for option in find_component(app.layout, f"{APP_NAME}-CT").options]
    assert choices == ["7", "A", "B", "C", "a"]
    heading, results = run_search(app, WEEK, CT="C", PN=["C410", "A100"])
    assert heading == "84 rows" and {row["PN"] for row in results["data"]} == {"C410"}


def test_importing_the_file_builds_no_app_and_adds_no_callback_to_another_app():
    found = run_python(IMPORT_SCRIPT)
    assert found["apps_built_by_the_import"] == 0
    assert len(found["outputs"]) == 2 and not any(APP_NAME in output for output in found["outputs"])


def test_running_the_file_builds_the_page_and_serves_it_once_without_debug_mode():
    found = run_python(RUN_SCRIPT)
    assert found["ran"] == [{"callbacks": 2, "options": {"debug": False, "port": 8888}}]
    assert search_page.PORT == 8888
    assert len(found["printed"]) == 2
    loaded = r"The table has 8,352 rows and 8 columns\. It was loaded in \d+\.\d s\."
    assert re.fullmatch(loaded, found["printed"][0])
    assert re.fullmatch(r"The page was built in \d+\.\d s\.", found["printed"][1])


@pytest.mark.parametrize("dates, ranges", [
    ([], []),
    (["2024-10-07"], [("2024-10-07", "2024-10-07")]),
    (["2024-10-08", "2024-10-06", "2024-10-07", "2024-10-07"], [("2024-10-06", "2024-10-08")]),
    (["2024-10-06", "2024-10-08"], [("2024-10-06", "2024-10-06"), ("2024-10-08", "2024-10-08")]),
    (["2023-02-28", "2023-03-01", "2024-02-28", "2024-03-01"],
     [("2023-02-28", "2023-03-01"), ("2024-02-28", "2024-02-28"), ("2024-03-01", "2024-03-01")]),
    (["2024-01-01", "2023-12-31", "2023-12-30", "2024-01-03"],
     [("2023-12-30", "2024-01-01"), ("2024-01-03", "2024-01-03")]),
])
def test_days_that_follow_each_other_are_joined_into_ranges(dates, ranges):
    assert search_page.list_date_ranges(dates) == ranges


def test_dates_of_a_search_are_described_as_ranges_with_the_number_of_days():
    describe = search_page.describe_dates
    assert describe([]) == "any"
    assert describe(["2024-10-07"]) == "2024-10-07 (1 day)"
    assert describe(WEEK) == "2024-10-06 to 2024-10-12 (7 days)"
    mixed = WEEK[:3] + ["2024-10-20", "2024-10-10"]
    assert describe(mixed) == "2024-10-06 to 2024-10-08, 2024-10-10, 2024-10-20 (5 days)"
    assert describe(PAGE_DAYS) == "2024-07-01 to 2024-10-24 (116 days)"
    every_other = PAGE_DAYS[::2]
    assert describe(every_other[:11]).endswith(", 2024-07-19, 2024-07-21 (11 days)")
    assert len(", ".join(every_other[:11])) == 130 == search_page.MAX_DATES_LENGTH
    assert describe(every_other[:12]) == "12 days in 12 ranges, from 2024-07-01 to 2024-07-23"
    mondays = ["2024-07-01", "2024-07-08", "2024-07-15", "2024-07-22", "2024-07-29", "2024-08-05"]
    starts = [datetime.date.fromisoformat(day) for day in mondays]
    weeks = [str(day + datetime.timedelta(days=more)) for day in starts for more in range(5)]
    assert describe(weeks[:25]) == (
        "2024-07-01 to 2024-07-05, 2024-07-08 to 2024-07-12, 2024-07-15 to 2024-07-19, 2024-07-22 to 2024-07-26, "
        "2024-07-29 to 2024-08-02 (25 days)"
    )
    assert describe(weeks) == "30 days in 6 ranges, from 2024-07-01 to 2024-08-09"
    assert describe(every_other) == "58 days in 58 ranges, from 2024-07-01 to 2024-10-23"
    holes = [day for day in PAGE_DAYS if day[-1] != "5"]
    assert describe(holes) == "105 days in 12 ranges, from 2024-07-01 to 2024-10-24"


def test_dates_take_a_line_of_their_own_in_the_summary_and_no_range_is_broken_over_two_lines():
    build, describe = search_page.build_dates, search_page.describe_dates
    none = build("Dates", describe([]), [])
    assert read_text(none) == "Dates: any"
    assert none.style == search_page.SUMMARY_NO_DATES_STYLE == {"flex": "0 0 100%", "color": search_page.UNSET_COLOR}
    mixed = WEEK[:3] + ["2024-10-20", "2024-10-10"]
    few = build("Dates", describe(mixed), mixed)
    assert type(few).__name__ == "Div" and few.style == {"flex": "0 0 100%"}
    assert read_text(few) == "Dates: " + describe(mixed)
    ranges = [part for part in few.children if type(part).__name__ == "Span"]
    assert [one.children for one in ranges] == ["2024-10-06 to 2024-10-08", "2024-10-10", "2024-10-20"]
    assert all(one.style == {"whiteSpace": "nowrap"} for one in ranges)


def test_many_ranges_of_dates_are_one_line_that_lists_them_all_when_it_is_clicked():
    every_other = PAGE_DAYS[::2]
    entry = search_page.build_dates("Dates", search_page.describe_dates(every_other), every_other)
    assert type(entry).__name__ == "Details" and entry.style == {"flex": "0 0 100%"}
    line, listed = entry.children
    assert type(line).__name__ == "Summary"
    assert read_text(line) == "Dates: 58 days in 58 ranges, from 2024-07-01 to 2024-10-23"
    assert [one.children for one in listed.children] == every_other
    assert all(one.style == {"whiteSpace": "nowrap"} for one in listed.children)
    assert (listed.style["display"], listed.style["overflowY"], listed.style["maxHeight"]) == ("grid", "auto", "7.5em")
    holes = [day for day in PAGE_DAYS if day[-1] != "5"]
    listed = search_page.build_dates("Dates", search_page.describe_dates(holes), holes).children[1]
    assert [one.children for one in listed.children][:2] == ["2024-07-01 to 2024-07-04", "2024-07-06 to 2024-07-14"]
    assert len(listed.children) == 12
    for count, kind in [(11, "Div"), (12, "Details")]:
        some = every_other[:count]
        assert type(search_page.build_dates("Dates", search_page.describe_dates(some), some)).__name__ == kind


def test_search_is_described_with_one_entry_for_each_filter():
    assert search_page.describe_search() == [
        ("Dates", "any", False), ("SL", "any", False), ("ST", "any", False), ("PN", "any", False), ("CT", "any", False),
        ("Anomalous only", "no", False), ("N only", "no", False), ("Sorted by", "nothing", False),
    ]
    many = [f"PN{number}" for number in range(15)]
    described = search_page.describe_search(["SL1", "SL2"], "ST3", "A", many, "value", ["on"], [], WEEK)
    assert described == [
        ("Dates", "2024-10-06 to 2024-10-12 (7 days)", True), ("SL", "SL1, SL2", True), ("ST", "ST3", True),
        ("PN", "PN0, PN1, PN2, PN3, PN4, PN5, PN6, PN7, PN8, PN9, PN10, PN11 and 3 more values", True),
        ("CT", "starts with A", True), ("Anomalous only", "yes", True), ("N only", "no", False),
        ("Sorted by", "value", True),
    ]


def test_page_has_the_search_on_the_left_and_the_summary_above_the_results_on_the_right(app):
    split = app.layout.children[0]
    assert split.style == search_page.SPLIT_STYLE and split.style["display"] == "flex"
    search, display = split.children
    assert (search.id, display.id) == (f"{APP_NAME}-search", f"{APP_NAME}-display")
    assert (search.style, display.style) == (search_page.SEARCH_STYLE, search_page.DISPLAY_STYLE)
    held = [one.id for one in list_components(search) if getattr(one, "id", None)]
    assert get_dates_id(APP_NAME) in held and f"{APP_NAME}-search_button" in held
    assert all(f"{APP_NAME}-{name}" in held for name in FILTERS)
    loading = display.children
    summary, results = loading.children
    assert type(loading).__name__ == "Loading" and summary.id == f"{APP_NAME}-searched"
    assert results.id == f"{APP_NAME}-search_results"
    assert results.children.style == {"display": "none"} and results.children.children.id == f"{APP_NAME}-table"
    assert [read_text(line) for line in summary.children] == [search_page.NOT_SEARCHED]
    if "target_components" in loading.available_properties:
        targets = {f"{APP_NAME}-searched": "children", f"{APP_NAME}-search_results": "children"}
        assert loading.target_components == targets and loading.delay_show == 200


def test_search_shows_what_was_searched_for_above_what_was_found(app):
    shown = show_search(app, WEEK, PN=["PN1"], CT="A", a_search=["on"], sort="value")
    assert shown["summary"] == [
        ("Dates: 2024-10-06 to 2024-10-12 (7 days)", False), ("SL: any", True), ("ST: any", True), ("PN: PN1", False),
        ("CT: starts with A", False), ("Anomalous only: yes", False), ("N only: no", True), ("Sorted by: value", False),
    ]
    found = search_table(search_page.sumdf, None, None, "A", ["PN1"], "value", True, False, WEEK)[0]
    assert len(found) > 1 and shown["heading"] == f"{len(found)} rows"
    assert [row["id"] for row in shown["table"]["data"]] == list(found.index)
    assert re.fullmatch(r"Searched 8,352 rows in \d+\.\d\d s\.", shown["note"]) and shown["error"] is None
    assert show_search(app, None)["summary"][0] == ("Dates: any", True)
    many = show_search(app, PAGE_DAYS[::2])
    assert many["summary"][0][0].startswith("Dates: 58 days in 58 ranges, from 2024-07-01 to 2024-10-232024-07-01")
    assert many["heading"] == "4,176 rows" and len(many["summary"]) == 8


def test_search_that_stops_with_an_error_shows_the_error_on_the_page(app, monkeypatch, capsys):
    shown = show_search(app, WEEK, sort="no such column")
    assert shown["heading"] == "The search stopped with an error." and shown["table"] is None
    assert shown["error"] == "KeyError: 'no such column'"
    assert shown["summary"][-1] == ("Sorted by: no such column", False)
    assert "Traceback" in capsys.readouterr().err

    def stop_search(*values, **options):
        raise RuntimeError("the table is gone")

    monkeypatch.setattr(search_page, "search_table", stop_search)
    shown = show_search(app, WEEK)
    assert shown["heading"] == "The search stopped with an error."
    assert shown["error"] == "RuntimeError: the table is gone"
    assert shown["summary"][0] == ("Dates: 2024-10-06 to 2024-10-12 (7 days)", False)
    assert "RuntimeError: the table is gone" in capsys.readouterr().err
    shown = show_search(app, ["not a day"])
    assert shown["error"].startswith("ValueError: ") and shown["summary"] is None


def test_rows_with_any_kind_of_value_are_listed_as_values_that_a_grid_can_show():
    rows = pd.DataFrame({
        "day": [datetime.date(2024, 7, 1), None],
        "moment": pd.to_datetime(["2024-07-01 05:30:00", None]),
        "whole": pd.array([3, None], dtype="Int64"),
        "flag": pd.array([True, None], dtype="boolean"),
        "amount": [decimal.Decimal("1.50"), float("inf")],
        "parts": [["a", "b"], {"k": 1}],
        "raw": [b"xy", np.float64("nan")],
        "wait": pd.to_timedelta(["1 days", None]),
        "kind": pd.Categorical(["x", None]),
        7: [np.int64(5), np.bool_(True)],
        "stamp": pd.Series([pd.Timestamp("2024-07-01"), pd.Timestamp("2024-07-01 05:30")], dtype=object),
    })
    listed = list_rows(rows)
    assert listed == [
        {"day": "2024-07-01", "moment": "2024-07-01 05:30:00", "whole": 3, "flag": True, "amount": "1.50",
         "parts": "['a', 'b']", "raw": "b'xy'", "wait": "1 days 00:00:00", "kind": "x", "7": 5, "stamp": "2024-07-01"},
        {"day": None, "moment": None, "whole": None, "flag": None, "amount": None, "parts": "{'k': 1}",
         "raw": None, "wait": None, "kind": None, "7": True, "stamp": "2024-07-01 05:30:00"},
    ]
    assert [type(value) for value in listed[0].values()] == [str, str, int, bool, str, str, str, str, str, int, str]
    json.dumps(listed, allow_nan=False)


def test_columns_that_are_hidden_are_left_out_of_the_table_of_results_and_do_not_go_to_the_browser(monkeypatch):
    table = search_page.build_table()
    rows, _ = search_table(table, dates=WEEK, sort="value")
    assert search_page.HIDDEN_COLUMNS == []
    every = build_results(rows).data
    hidden = ["value", COLUMNS["st"]]
    monkeypatch.setattr(search_page, "HIDDEN_COLUMNS", hidden)
    results = build_results(rows)
    kept = [column for column in table.columns if column not in hidden]
    assert [column["id"] for column in results.columns] == ["view", *kept] and len(kept) == len(table.columns) - 2
    assert results.data == [{name: value for name, value in row.items() if name not in hidden} for row in every]
    assert [row["id"] for row in results.data] == list(rows.index) and len(rows) > 5


def test_rows_keep_their_colors_their_ids_and_their_view_when_the_anomalous_and_the_n_columns_are_hidden(monkeypatch):
    rows, _ = search_table(search_page.build_table(), dates=WEEK)
    every = build_results(rows)
    monkeypatch.setattr(search_page, "HIDDEN_COLUMNS", [COLUMNS["anomalous"], COLUMNS["n"]])
    results = build_results(rows)
    flags = [row[search_page.ROW_FLAG] for row in results.data]
    assert flags == [int(value) for value in rows[COLUMNS["anomalous"]]] and set(flags) == {0, 1}
    assert results.style_data_conditional == every.style_data_conditional
    assert not any(COLUMNS["anomalous"] in row or COLUMNS["n"] in row for row in results.data)
    assert [(row["id"], row["view"]) for row in results.data] == [(label, "View") for label in rows.index]


@pytest.mark.parametrize("hidden, left_out", [
    ("value", ["value"]), (("value",), ["value"]), ({"value"}, ["value"]), (["value", "value"], ["value"]),
    (None, []), ("", []), ([], []), (["no such column"], []), (["VALUE"], []),
])
def test_hidden_columns_are_one_name_or_several_and_a_name_that_is_no_column_leaves_nothing_out(
        monkeypatch, hidden, left_out):
    table = search_page.build_table()
    monkeypatch.setattr(search_page, "HIDDEN_COLUMNS", hidden)
    assert search_page.list_shown_columns(table) == [column for column in table.columns if column not in left_out]


@pytest.mark.parametrize("hidden", [[7], ["7"]])
def test_column_whose_name_is_a_number_is_hidden_by_that_number_or_by_its_text(monkeypatch, hidden):
    rows = search_page.build_table().head(3).copy()
    rows[7] = [1, 2, 3]
    assert "7" in [column["id"] for column in build_results(rows).columns]
    monkeypatch.setattr(search_page, "HIDDEN_COLUMNS", hidden)
    results = build_results(rows)
    assert "7" not in [column["id"] for column in results.columns] and not any("7" in row for row in results.data)


def test_table_with_every_column_hidden_still_has_its_rows_with_their_view(monkeypatch):
    rows, _ = search_table(search_page.build_table(), dates=WEEK)
    monkeypatch.setattr(search_page, "HIDDEN_COLUMNS", list(rows.columns))
    results = build_results(rows)
    assert [column["id"] for column in results.columns] == ["view"]
    assert [row["id"] for row in results.data] == list(rows.index) and len(rows) > 5
    assert all(set(row) == {"view", "id", search_page.ROW_FLAG} for row in results.data)


def test_rows_without_columns_are_listed_as_one_empty_dictionary_each():
    rows = search_page.build_table().head(4)
    assert list_rows(rows[[]]) == [{}, {}, {}, {}]
    assert list_rows(rows.head(0)[[]]) == []


def test_more_rows_go_to_the_browser_when_columns_of_a_wide_table_are_hidden(monkeypatch):
    table = search_page.build_table()
    extra = [table[["value"]].head(3).add_prefix(f"extra {number} ") for number in range(92)]
    wide = pd.concat([table.head(3)] + extra, axis=1)
    assert search_page.limit_rows(wide) == 1000
    monkeypatch.setattr(search_page, "HIDDEN_COLUMNS", [name for name in wide.columns if name.startswith("extra")][:80])
    assert len(search_page.list_shown_columns(wide)) == 20 and search_page.limit_rows(wide) == 5000


def test_page_with_a_hidden_column_still_sorts_by_it_and_shows_it_in_the_window_of_a_row(monkeypatch):
    monkeypatch.setattr(search_page, "HIDDEN_COLUMNS", ["value"])
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        app = build_app()
    heading, results = run_search(app, WEEK, sort="value")
    expected = search_table(search_page.sumdf, dates=WEEK, sort="value")[0]
    assert heading == describe_count(len(expected), len(expected)) and len(expected) > 5
    assert "value" not in [column["id"] for column in results["columns"]]
    assert not any("value" in row for row in results["data"])
    assert [row["id"] for row in results["data"]] == list(expected.index)
    assert "value" in [option["value"] for option in find_component(app.layout, f"{APP_NAME}-sort").options]
    answer = click_cell(app, results["data"][1]["id"], "view").get_json()["response"]
    lines = [read_text(part) for part in answer[f"{APP_NAME}-row"]["children"]]
    assert f"value: {expected.iloc[1]['value']}" in lines and len(lines) == len(expected.columns)


def test_hidden_name_that_is_no_column_is_said_in_a_warning_when_the_page_is_built_and_the_page_is_built(monkeypatch):
    monkeypatch.setattr(search_page, "HIDDEN_COLUMNS", ["Value ", "no such column", COLUMNS["pn"]])
    with pytest.warns(UserWarning) as caught:
        layout = search_page.build_layout()
    said = [str(one.message) for one in caught if one.category is UserWarning]
    start = "HIDDEN_COLUMNS names "
    end = ", and the table has no column of that name, so no column is left out for it."
    assert said == [f'{start}"Value "{end} Did you mean "value"?', f'{start}"no such column"{end}']
    assert said == search_page.describe_unknown_hidden_columns(search_page.sumdf)
    assert find_component(layout, f"{APP_NAME}-search_button").id == f"{APP_NAME}-search_button"


def test_fewer_rows_go_to_the_browser_when_the_table_has_many_columns(app, monkeypatch):
    table = search_page.build_table()
    assert search_page.limit_rows(table) == 5000
    extra = [table[["value"]].head(3).add_prefix(f"extra {number} ") for number in range(92)]
    wide = pd.concat([table.head(3)] + extra, axis=1)
    assert len(wide.columns) == 100 and search_page.limit_rows(wide) == 1000
    assert search_page.limit_rows(types.SimpleNamespace(columns=range(300000))) == 1
    monkeypatch.setattr(search_page, "MAX_CELLS", 80)
    heading, results = run_search(app, WEEK)
    assert heading == "Showing the first 10 of 504 rows" and len(results["data"]) == 10


STYLE_ARGUMENTS = ("style", "inputStyle", "labelStyle", "style_table", "style_header", "style_cell", "style_data")
LOOK_ARGUMENTS = STYLE_ARGUMENTS + ("color", "size", "type")
RULE_ARGUMENTS = ("style_data_conditional", "style_cell_conditional")


def read_look():
    """Read the file of the page, and the names that the look of the page defines near its top.

    Returns:
        tuple: The text of the file, the file as a tree of its code, and the
            names that are assigned between the two comments that mark the
            look of the page.
    """
    folder = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(folder, "search_table.py"), encoding="utf-8") as file:
        source = file.read()
    lines = source.split("\n")
    first = next(number for number, line in enumerate(lines, 1) if line.startswith("# The look of the page."))
    last = next(number for number, line in enumerate(lines, 1) if line.startswith("# The end of the look of the page."))
    tree = ast.parse(source)
    names = [target.id for node in tree.body if isinstance(node, ast.Assign) and first < node.lineno < last
             for target in node.targets]
    return source, tree, names


def collect_styles(part, found):
    """Collect every style that a component, and every component inside it, carries."""
    if isinstance(part, (list, tuple)):
        for one in part:
            collect_styles(one, found)
    if not hasattr(part, "to_plotly_json"):
        return
    found.extend(getattr(part, name) for name in STYLE_ARGUMENTS if isinstance(getattr(part, name, None), dict))
    for name in RULE_ARGUMENTS:
        found.extend(getattr(part, name, None) or [])
    collect_styles(getattr(part, "children", None), found)


def test_look_of_the_page_is_named_in_one_part_at_the_top_of_the_file():
    source, tree, names = read_look()
    assert len(names) == len(set(names)) > 50
    assert {"RESULTS_STYLE", "NORMAL_ROW_STYLE", "ANOMALOUS_COLOR", "WINDOW_SIZE", "SEARCH_BUTTON_COLOR"} <= set(names)
    first_function = min(node.lineno for node in tree.body if isinstance(node, ast.FunctionDef))
    assert all(node.lineno < first_function for node in tree.body if isinstance(node, ast.Assign)
               for target in node.targets if target.id in names)
    elsewhere = [target.id for node in tree.body if isinstance(node, ast.Assign) for target in node.targets
                 if target.id not in names and target.id.endswith(("_STYLE", "_COLOR", "_SIZE"))]
    assert elsewhere == []


def test_nothing_below_the_look_sets_a_style_a_color_or_a_size_of_its_own():
    _, tree, names = read_look()

    def is_named(value):
        if isinstance(value, ast.IfExp):
            return is_named(value.body) and is_named(value.orelse)
        return isinstance(value, ast.Name) and value.id in names

    def is_rule(value):
        return (isinstance(value, ast.Call) and getattr(value.func, "id", None) == "_style_when"
                and len(value.args) == 2 and is_named(value.args[1]))

    checked, wrong = 0, []
    for node in ast.walk(tree):
        for keyword in getattr(node, "keywords", []) if isinstance(node, ast.Call) else []:
            if keyword.arg in LOOK_ARGUMENTS:
                checked += 1
                wrong += [] if is_named(keyword.value) else [f"line {keyword.value.lineno}: {keyword.arg}"]
            if keyword.arg in RULE_ARGUMENTS:
                checked += 1
                is_list_of_rules = isinstance(keyword.value, ast.List) and all(map(is_rule, keyword.value.elts))
                wrong += [] if is_list_of_rules else [f"line {keyword.value.lineno}: {keyword.arg}"]
    assert wrong == [] and checked > 45
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "search_table.py"), encoding="utf-8") as file:
        assert "className" not in file.read()


def test_every_name_of_the_look_is_used_by_the_page():
    source, _, names = read_look()
    unused = [name for name in names if len(re.findall(rf"\b{name}\b", source)) < 2]
    assert unused == []


def test_every_style_of_the_look_reaches_a_part_of_the_page(monkeypatch):
    names = [name for name in read_look()[2] if name.endswith("_STYLE")]
    assert len(names) > 40
    for name in names:
        monkeypatch.setattr(search_page, name, {"outline": name})
    found = []
    collect_styles(search_page.build_layout(), found)
    for dates in [[], WEEK, PAGE_DAYS[::2]]:
        collect_styles(search_page.build_summary(search_page.describe_search(dates=dates, pn=["PN1"]), dates), found)
    collect_styles(search_page.show_search_results(1, None, None, None, None, None, [], [], WEEK)[1], found)
    collect_styles(search_page.build_failure(ValueError("made up")), found)
    collect_styles(search_page.build_window_content(search_page.sumdf.loc[300])[1], found)
    reached = {style.get("outline") for style in found}
    assert sorted(set(names) - reached) == []


def test_changing_a_name_of_the_look_changes_that_part_of_the_page(monkeypatch):
    changed = {"border": "2px dashed rgb(1, 2, 3)"}
    styles = ["RESULTS_STYLE", "SUMMARY_STYLE", "SEARCH_STYLE", "WINDOW_BODY_STYLE", "NORMAL_ROW_STYLE"]
    for name in styles + ["HEADING_STYLE"]:
        monkeypatch.setattr(search_page, name, changed)
    monkeypatch.setattr(search_page, "WINDOW_SIZE", "xl")
    monkeypatch.setattr(search_page, "SEARCH_BUTTON_COLOR", "success")
    layout = search_page.build_layout()
    for part in ["search_results", "searched", "search", "row"]:
        assert find_component(layout, f"{APP_NAME}-{part}").style == changed
    assert find_component(layout, f"{APP_NAME}-window").size == "xl"
    assert find_component(layout, f"{APP_NAME}-search_button").color == "success"
    heading, _, table = search_page.show_search_results(1, None, None, None, None, None, [], [], WEEK)[1]
    assert heading.style == changed and table.style_data == changed
    assert table.style_data_conditional[0]["backgroundColor"] == search_page.ANOMALOUS_COLOR
