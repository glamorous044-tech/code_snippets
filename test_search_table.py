"""Tests for search_table: the search, and the page that tries it."""

import json
import os
import shutil
import subprocess
import sys
import warnings

import numpy as np
import pandas as pd
import pytest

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
    (0, 0, "0 rows"),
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
import json
import os
import runpy
import sys

from dash import Dash

sys.path.insert(0, sys.argv[1])
ran = []
Dash.run = lambda self, **options: ran.append({"callbacks": len(self.callback_map), "options": options})
runpy.run_path(os.path.join(sys.argv[1], "search_table.py"), run_name="__main__")
print(json.dumps(ran))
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


def run_search(app, dates, **chosen):
    """Press Search with the given dates and filters, and return the heading and the table."""
    states = [(f"{APP_NAME}-{name}", "value", chosen.get(name)) for name in FILTERS]
    states.append((get_dates_id(APP_NAME), "data", dates))
    button = f"{APP_NAME}-search_button"
    answer = ask(app, "search_results", [(button, "n_clicks", 1)], f"{button}.n_clicks", states).get_json()
    heading, table = answer["response"][f"{APP_NAME}-search_results"]["children"]
    return heading["props"]["children"], table["props"]


def click_cell(app, row_id, column_id, was_closed=False):
    """Click a cell of the table of results, or the Close button, and return the answer."""
    cell = {"row": 0, "column": 0, "row_id": row_id, "column_id": column_id}
    inputs = [(f"{APP_NAME}-table", "active_cell", cell), (f"{APP_NAME}-close", "n_clicks", 1 if was_closed else None)]
    changed = f"{APP_NAME}-close.n_clicks" if was_closed else f"{APP_NAME}-table.active_cell"
    return ask(app, "window", inputs, changed)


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


def test_anomalous_rows_are_colored_by_one_rule_for_the_whole_table():
    results = build_results(search_table(search_page.build_table(), dates=WEEK)[0])
    rules = [rule for rule in results.style_data_conditional if "filter_query" in rule["if"]]
    color = search_page.ANOMALOUS_COLOR
    assert len(results.style_data_conditional) == 2
    assert rules == [{"if": {"filter_query": '{anomalous} = "yes"'}, "backgroundColor": color}]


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
    heading, table = run_search(app, ["2031-01-01"])
    assert (heading, table["data"]) == ("0 rows", [])


def test_click_on_view_opens_the_window_with_that_row(app):
    answer = click_cell(app, 300, "view").get_json()["response"]
    assert answer[f"{APP_NAME}-window"]["style"] == search_page.SHOWN
    lines = [line["props"]["children"] for line in answer[f"{APP_NAME}-row"]["children"]]
    row = search_page.sumdf.loc[300]
    assert lines[0] == f"date: {row[COLUMNS['date']]:%Y-%m-%d}"
    assert f"PN: {row[COLUMNS['pn']]}" in lines and f"value: {row['value']}" in lines
    assert f"{APP_NAME}-table" not in answer


def test_click_on_another_column_opens_nothing(app):
    answer = click_cell(app, 300, COLUMNS["pn"])
    assert answer.status_code == 204 or answer.get_json()["response"] == {}


def test_close_hides_the_window_and_unselects_the_cell(app):
    answer = click_cell(app, 300, "view", was_closed=True).get_json()["response"]
    assert answer[f"{APP_NAME}-window"]["style"] == search_page.HIDDEN
    assert answer[f"{APP_NAME}-table"]["active_cell"] is None


def test_every_id_of_the_page_holds_the_name_of_the_app(app):
    ids = [one.id for one in list_components(app.layout) if getattr(one, "id", None)]
    assert len(ids) == 17 and len({json.dumps(one, sort_keys=True) for one in ids}) == 17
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
    assert calls == [((None, None, None, None, None, PAGE_DAYS), {"name": APP_NAME})]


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
    lines = [line["props"]["children"] for line in answer[f"{APP_NAME}-row"]["children"]]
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


def test_running_the_file_builds_the_page_and_serves_it():
    assert run_python(RUN_SCRIPT) == [{"callbacks": 2, "options": {"debug": True}}]
