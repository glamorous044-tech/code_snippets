"""Tests for search_table_example."""

import json

import pandas as pd

import search_table_example
from date_calendar import get_dates_id
from search_table import COLUMNS, describe_count, search_table
from search_table_example import APP_NAME, PAGE_SIZE, build_results, build_table

WEEK = ["2024-10-06", "2024-10-07", "2024-10-08", "2024-10-09", "2024-10-10", "2024-10-11", "2024-10-12"]
FILTERS = ["SL", "ST", "CT", "PN", "sort", "a_search", "n_search"]


def ask(output, inputs, changed, states=()):
    """Ask the app to run one callback, as the browser does.

    Args:
        output (str): Part of the name of the callback's output.
        inputs (list of tuple): Id, property and value of each Input.
        changed (str): Id and property of the Input that changed.
        states (list of tuple): Id, property and value of each State.
    Returns:
        flask.Response: What the app answered.
    """
    name = next(key for key in search_table_example.app.callback_map if output in key)
    parts = [part.rsplit(".", 1) for part in name.strip(".").split("...")]
    outputs = [{"id": one, "property": prop} for one, prop in parts]
    request = {
        "output": name, "outputs": outputs if len(outputs) > 1 else outputs[0], "changedPropIds": [changed],
        "inputs": [{"id": one, "property": prop, "value": value} for one, prop, value in inputs],
        "state": [{"id": one, "property": prop, "value": value} for one, prop, value in states],
    }
    return search_table_example.app.server.test_client().post("/_dash-update-component", json=request)


def run_search(dates, **chosen):
    """Press Search with the given dates and filters, and return the heading and the table."""
    states = [(f"{APP_NAME}-{name}", "value", chosen.get(name)) for name in FILTERS]
    states.append((get_dates_id(APP_NAME), "data", dates))
    button = f"{APP_NAME}-search_button"
    answer = ask("search_results", [(button, "n_clicks", 1)], f"{button}.n_clicks", states).get_json()
    heading, table = answer["response"][f"{APP_NAME}-search_results"]["children"]
    return heading["props"]["children"], table["props"]


def click_cell(row_id, column_id, was_closed=False):
    """Click a cell of the table of results, or the Close button, and return the answer."""
    cell = {"row": 0, "column": 0, "row_id": row_id, "column_id": column_id}
    inputs = [(f"{APP_NAME}-table", "active_cell", cell), (f"{APP_NAME}-close", "n_clicks", 1 if was_closed else None)]
    changed = f"{APP_NAME}-close.n_clicks" if was_closed else f"{APP_NAME}-table.active_cell"
    return ask("window", inputs, changed)


def test_made_up_table_has_dates_and_categories():
    table = build_table()
    assert len(table) == 6 * 4 * 116 * 3
    assert pd.api.types.is_datetime64_any_dtype(table[COLUMNS["date"]])
    assert all(isinstance(table[COLUMNS[name]].dtype, pd.CategoricalDtype) for name in ["pn", "st", "sl", "ct"])


def test_results_have_a_view_column_an_id_per_row_and_one_page_of_rows_at_a_time():
    table = build_table()
    rows, _ = search_table(table, dates=WEEK, sort="value")
    results = build_results(rows)
    assert results.page_size == PAGE_SIZE
    assert [column["id"] for column in results.columns] == ["view", *table.columns]
    assert [row["id"] for row in results.data] == list(rows.index)
    assert {row["view"] for row in results.data} == {"View"}
    assert {row[COLUMNS["date"]] for row in results.data} == set(WEEK)
    assert {row[COLUMNS["anomalous"]] for row in results.data} == {"yes", "no"}
    json.dumps(results.data)


def test_n_column_shows_the_icon_where_n_is_true_and_nothing_where_it_is_not():
    table = build_table()
    rows, _ = search_table(table, dates=WEEK)
    results = build_results(rows)
    shown = [row[COLUMNS["n"]] for row in results.data]
    assert shown == [search_table_example.N_ICON if is_true else "" for is_true in rows[COLUMNS["n"]]]
    assert set(shown) == {search_table_example.N_ICON, ""} and len(search_table_example.N_ICON) == 1
    assert results.style_cell_conditional == [{"if": {"column_id": COLUMNS["n"]}, "textAlign": "center"}]


def test_anomalous_rows_are_colored_by_one_rule_for_the_whole_table():
    results = build_results(search_table(build_table(), dates=WEEK)[0])
    rules = [rule for rule in results.style_data_conditional if "filter_query" in rule["if"]]
    color = search_table_example.ANOMALOUS_COLOR
    assert len(results.style_data_conditional) == 2
    assert rules == [{"if": {"filter_query": '{anomalous} = "yes"'}, "backgroundColor": color}]


def test_search_button_shows_the_heading_and_the_table():
    heading, table = run_search(WEEK)
    assert heading == "504 rows"
    assert len(table["data"]) == 504 and table["page_size"] == PAGE_SIZE
    heading, table = run_search(WEEK, PN=["PN1"], ST=["ST2", "ST3"], SL=["SL0"], CT="A", n_search=["on"], sort="value")
    searched = search_table_example.sumdf
    found = search_table(searched, ["SL0"], ["ST2", "ST3"], "A", ["PN1"], "value", False, True, WEEK)[0]
    assert 1 < len(found) < 14
    assert heading == describe_count(len(found), len(found))
    assert [row["id"] for row in table["data"]] == list(found.index)
    assert run_search(None)[0] == "Showing the first 5,000 of 8,352 rows"


def test_click_on_view_opens_the_window_with_that_row():
    answer = click_cell(300, "view").get_json()["response"]
    assert answer[f"{APP_NAME}-window"]["style"] == search_table_example.SHOWN
    lines = [line["props"]["children"] for line in answer[f"{APP_NAME}-row"]["children"]]
    row = search_table_example.sumdf.loc[300]
    assert lines[0] == f"date: {row[COLUMNS['date']]:%Y-%m-%d}"
    assert f"PN: {row[COLUMNS['pn']]}" in lines and f"value: {row['value']}" in lines
    assert f"{APP_NAME}-table" not in answer


def test_click_on_another_column_opens_nothing():
    answer = click_cell(300, COLUMNS["pn"])
    assert answer.status_code == 204 or answer.get_json()["response"] == {}


def test_close_hides_the_window_and_unselects_the_cell():
    answer = click_cell(300, "view", was_closed=True).get_json()["response"]
    assert answer[f"{APP_NAME}-window"]["style"] == search_table_example.HIDDEN
    assert answer[f"{APP_NAME}-table"]["active_cell"] is None


def test_every_id_of_the_page_holds_the_name_of_the_app():
    def list_ids(component):
        children = getattr(component, "children", None)
        nested = children if isinstance(children, list) else [children] if hasattr(children, "children") else []
        own = [component.id] if getattr(component, "id", None) else []
        return own + [found for child in nested for found in list_ids(child)]

    ids = list_ids(search_table_example.app.layout)
    assert len(ids) > 15
    assert all(APP_NAME in json.dumps(one) for one in ids)
