"""Tests for search_table."""

import json
import warnings

import numpy as np
import pandas as pd
import pytest

from search_table import COLUMNS, describe_count, list_rows, search_table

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
