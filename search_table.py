"""Search page for a large summary table: a fast search and a small page to try it on.

Run this file and open the address that it prints, which is on port PORT.
The search is on the left: select dates in the calendar, choose filters, and
press Search. The right shows what was searched for at the top, with days
that follow each other joined into ranges, and the rows that were found
below it. A long list of ranges is summed up in one line, which lists them
when it is clicked. The rows that are anomalous are red and the other rows
are green, and the rows where N is true show N_ICON in the N column. A
click on View in a row opens
a window with that row. The file needs date_calendar.py next to it, and
dash-bootstrap-components.

The look of the page is in one part near the top of this file, which a
comment marks. Every style, color and size of the page is a name there,
such as RESULTS_STYLE for the results, and the rest of the file only uses
those names. A style is given to its part of the page directly, so no style
sheet is needed to change the look. HIDDEN_COLUMNS, in the same part, names
the columns that the table of results leaves out.

The window is a standard dbc.Modal. What it shows for a row is in
build_window_content, in the part of this file that a comment marks as the
window.

To put the page into an app that exists, place build_layout() where the page
goes and call connect_callbacks(app) once. The app needs a Bootstrap style
sheet, as every page with dbc does. search_table_page.py does both for an app
that is made of pages.

Two things say which table is searched, and both are near the top:

- COLUMNS holds the names of the table's columns. The names on its left are
  the ones that this file uses, and they stay as they are. The names on its
  right are the names of the columns in the table, and those are changed.
- sumdf is the table. It is made up here. Load the real table in its place.

The page checks the table against COLUMNS when it starts, and says in plain
words what does not fit. In another app, call check_table once after
loading the table. The values of the filters, the days of the calendar and
the columns to sort by are read from the table, so the page follows it.

To use the search in another app, call search_table in the callback of that
app's search button::

    @app.callback(
        Output("search_results", "children"),
        Input("search_button", "n_clicks"),
        State("SL", "value"), State("ST", "value"), State("CT", "value"), State("PN", "value"),
        State("sort", "value"), State("a_search", "value"), State("n_search", "value"),
        State(get_dates_id("search"), "data"),
        prevent_initial_call=True,
    )
    def show_search_results(n_clicks, sl, st, ct, pn, sort, a_search, n_search, dates):
        rows, count = search_table(sumdf, sl, st, ct, pn, sort, a_search, n_search, dates)
        return [html.H4(describe_count(len(rows), count)), build_results(rows)]

Importing this file builds no app and adds no callback to another app. The
page is built by build_app, which is called only when the file is run.

A search that finds nothing says so in one line. A search that stops with
an error shows the error on the page, so that it cannot be taken for a
search that found nothing.

Five things keep the page fast with a large table:

- The page runs without Dash's debug mode. In debug mode Dash runs this file
  twice, in two processes, which loads the table twice and keeps it twice.
- search_table filters the table that was loaded once, without copying it
  first, and skips a filter without content. It reads one column per filter
  and builds only the rows that it returns, so a table with many columns
  costs no more to search. The search is fastest when the date column holds
  dates and the SL, ST, PN and CT columns are categories, but it gives the
  same rows when they hold text.
- At most MAX_ROWS rows of what was found go to the browser, and fewer when
  the table has so many columns that they would hold more than MAX_CELLS
  cells. The columns that HIDDEN_COLUMNS names do not go to the browser, and
  they do not count.
- The DataTable shows PAGE_SIZE rows at a time.
- The callback of the View link gets only the id of the row that was
  clicked, and reads that row from the table on the server. It does not ask
  the browser to send the rows of the DataTable back.

Every id of the page holds APP_NAME, so that no id can clash with one from
another part of an app.
"""

import datetime
import difflib
import re
import time
import traceback
import warnings

import numpy as np
import pandas as pd
import dash_bootstrap_components as dbc
from dash import Dash, Input, Output, State, callback_context, dash_table, dcc, html, no_update

from date_calendar import calendar_widget, get_dates_id

# The names on the left are the ones that this file uses. Keep them as they are, in lower case.
# The names on the right are the names of the columns in the table. Change those to the names in your table.
COLUMNS = {
    "date": "date",  # the day of the row, as dates or as yyyy-mm-dd text
    "sl": "SL",  # the SL filter chooses from the values of this column
    "st": "ST",  # the ST filter chooses from the values of this column
    "pn": "PN",  # the PN filter chooses from the values of this column
    "ct": "CT",  # the CT filter compares the first character of this column; it may be the column of "pn"
    "anomalous": "anomalous",  # True or 1 in the rows that are colored, which a_search keeps
    "n": "N",  # True or 1 in the rows that show the icon, which n_search keeps
}
NAMES = ("date", "sl", "st", "pn", "ct", "anomalous", "n")
ROW_FLAG = "row_is_anomalous"
RESERVED = ("id", "view", ROW_FLAG)
DAY_FORM = re.compile(r"\d{4}-\d{2}-\d{2}$")
PORT = 8888
MAX_ROWS = 5000
MAX_CELLS = 100000
MAX_LISTED = 12
MAX_DATES_LENGTH = 130
APP_NAME = "search-example"
N_ICON = "\u25cf"
NOT_SEARCHED = "Nothing has been searched yet. Choose what to search for on the left, and press Search."

# ----------------------------------------------------------------------------------------------------------------
# The look of the page. Every style, color and size of the page is a name in this part of the file, and nothing
# below it sets one. A style is the CSS of one part of the page, as a dictionary that names the CSS properties in
# camelCase. An empty dictionary leaves its part as the style sheet of the site draws it.
# ----------------------------------------------------------------------------------------------------------------
# Colors.
NORMAL_COLOR = "#d1e7dd"  # the rows that are not anomalous
ANOMALOUS_COLOR = "#f8d7da"  # the anomalous rows
LINK_COLOR = "#1a5fb4"  # the View link of a row
UNSET_COLOR = "#8a8f98"  # the filters that are not set, in the summary
NOTE_COLOR = "#57606a"  # the small line under the heading of the results
ERROR_COLOR = "#b00020"  # the heading of a search that stopped with an error
SUMMARY_COLOR = "#f6f8fa"  # the background of the summary
SUMMARY_EDGE_COLOR = "#c8ccd0"  # the border of the summary
SPINNER_COLOR = "#119DFF"  # the spinner that shows while a search runs
SEARCH_BUTTON_COLOR = "primary"  # the Search button, as the name of a Bootstrap color
CLOSE_BUTTON_COLOR = "primary"  # the Close button of the window, as the name of a Bootstrap color

# The page and its two sides.
PAGE_STYLE = {"padding": "12px"}  # the whole page
SPLIT_STYLE = {"display": "flex", "gap": "24px", "alignItems": "flex-start"}  # the row that holds the two sides
SEARCH_STYLE = {"flex": "0 0 auto"}  # the left side: the calendar, the filters and the Search button
DISPLAY_STYLE = {"flex": "1 1 0", "minWidth": 0}  # the right side: the summary and the results

# The left side.
CALENDAR_STYLE = {}  # the calendar. Its fontSize sets its size. Its colors are COLORS in date_calendar.py.
FILTERS_STYLE = {"display": "grid", "gridTemplateColumns": "1fr 1fr", "gap": "6px 10px", "margin": "10px 0"}
FILTER_STYLE = {}  # one filter with its label
WIDE_FILTER_STYLE = {"gridColumn": "1 / -1"}  # a filter that takes the whole width, which is Sort by
FILTER_LABEL_STYLE = {}  # the label of a filter
DROPDOWN_STYLE = {}  # the dropdown of a filter
CHECKS_STYLE = {"display": "flex", "gap": "18px", "margin": "0 0 10px"}  # the row of the two checkboxes
CHECK_STYLE = {}  # one checkbox with its label
CHECK_BOX_STYLE = {"marginRight": "6px"}  # the box of a checkbox
CHECK_LABEL_STYLE = {}  # the label of a checkbox
SEARCH_BUTTON_STYLE = {"width": "100%"}  # the Search button

# The summary of the search, at the top of the right side.
SPINNER_TYPE = "default"  # the spinner: "default", "circle", "dot", "cube" or "graph"
SUMMARY_STYLE = {
    "display": "flex", "flexWrap": "wrap", "gap": "4px 18px", "padding": "10px 12px",
    "border": f"1px solid {SUMMARY_EDGE_COLOR}", "background": SUMMARY_COLOR,
}
SUMMARY_HINT_STYLE = {"color": UNSET_COLOR}  # the line that the summary shows before the first search
SUMMARY_ENTRY_STYLE = {}  # a filter that is set
SUMMARY_UNSET_STYLE = {"color": UNSET_COLOR}  # a filter that is not set
SUMMARY_NAME_STYLE = {}  # the name of a filter, which is in bold
SUMMARY_DATES_STYLE = {"flex": "0 0 100%"}  # the dates, on a line of their own
SUMMARY_NO_DATES_STYLE = {"flex": "0 0 100%", "color": UNSET_COLOR}  # the dates when none are selected
SUMMARY_DATES_LINE_STYLE = {"cursor": "pointer"}  # the one line that sums up many dates, and lists them on a click
SUMMARY_RANGES_STYLE = {
    "display": "grid", "gridTemplateColumns": "repeat(auto-fill, minmax(13.5em, 1fr))", "gap": "2px 14px",
    "maxHeight": "7.5em", "overflowY": "auto", "margin": "4px 0 2px 1em",
}
SUMMARY_RANGE_STYLE = {"whiteSpace": "nowrap"}  # one range of dates

# The results, under the summary.
RESULTS_STYLE = {}  # everything under the summary: the heading, the note and the table
HEADING_STYLE = {"margin": "14px 0 2px"}  # the heading that says how many rows were found
NOTE_STYLE = {"color": NOTE_COLOR, "marginBottom": "10px"}  # the line that says how long the search took
ERROR_HEADING_STYLE = {"margin": "14px 0 2px", "color": ERROR_COLOR}  # the heading of a search that failed
ERROR_STYLE = {"whiteSpace": "pre-wrap"}  # the error itself
ERROR_NOTE_STYLE = {"color": NOTE_COLOR, "marginBottom": "10px"}  # the line that says where the full report is
HIDDEN_STYLE = {"display": "none"}  # the empty table that the page holds before the first search. Leave it.

# The table of results.
PAGE_SIZE = 25  # the number of rows that the table shows at a time
HIDDEN_COLUMNS = []  # the columns that the table leaves out, by their names in the table that is searched
TABLE_STYLE = {"overflowX": "auto"}  # the table as a whole
TABLE_HEADER_STYLE = {}  # the cells of the header
TABLE_CELL_STYLE = {}  # every cell, of the header and of the rows
NORMAL_ROW_STYLE = {"backgroundColor": NORMAL_COLOR}  # the cells of a row that is not anomalous
ANOMALOUS_ROW_STYLE = {"backgroundColor": ANOMALOUS_COLOR}  # the cells of an anomalous row
VIEW_CELL_STYLE = {"color": LINK_COLOR, "textDecoration": "underline", "cursor": "pointer"}  # the View link
N_CELL_STYLE = {"textAlign": "center"}  # the cells of the N column, which hold the icon

# The window that a click on View opens.
WINDOW_SIZE = "lg"  # "sm", "lg" or "xl", or None for the size between "sm" and "lg"
WINDOW_STYLE = {}  # the window as a whole
WINDOW_HEADER_STYLE = {}  # its header
WINDOW_TITLE_STYLE = {}  # the title in its header
WINDOW_BODY_STYLE = {}  # its body
WINDOW_LINE_STYLE = {}  # one line of its body
WINDOW_NAME_STYLE = {}  # the name of a column in a line, which is in bold
WINDOW_FOOTER_STYLE = {}  # its footer
CLOSE_BUTTON_STYLE = {}  # the Close button in its footer
# ----------------------------------------------------------------------------------------------------------------
# The end of the look of the page.
# ----------------------------------------------------------------------------------------------------------------


def _show_name(name):
    """Shows a name for a message as it is written in this file, in quotation marks when it is text."""
    return f'"{name}"' if isinstance(name, str) else repr(name)


def _join_names(names):
    """Joins names for a message."""
    return ", ".join(_show_name(name) for name in names)


def _show_entry(name):
    """Shows one entry of COLUMNS for a message, as it is written in this file."""
    return f'"{name}": {_show_name(COLUMNS[name])}'


def check_names(columns):
    """Checks that COLUMNS still has its own names on the left.

    Args:
        columns (dict): COLUMNS.
    Raises:
        ValueError: If columns is not a dictionary, or if one of NAMES is not
            on its left.
    """
    own = _join_names(NAMES)
    if not isinstance(columns, dict):
        raise ValueError(f"COLUMNS must be a dictionary with these names on the left: {own}.")
    missing = [name for name in NAMES if name not in columns]
    if missing:
        unknown = [name for name in columns if name not in NAMES]
        extra = f" Not one of them: {_join_names(unknown)}." if unknown else ""
        raise ValueError(
            f"COLUMNS must keep these names on the left, written as they are here: {own}. "
            f"Missing: {_join_names(missing)}.{extra} "
            'The name of a column of the table goes on the right, as in "pn": "your column".'
        )


class ColumnError(KeyError):
    """Error for a column that COLUMNS names and the table does not have.

    It is a KeyError, and it shows its message as plain text.
    """

    def __str__(self):
        return str(self.args[0])


def _has_column(table, column):
    """Says whether a table has a column of a name."""
    try:
        return column in table.columns
    except TypeError:
        return False


def _find_close_column(table, column):
    """Finds the column of a table whose name is nearly a given name.

    Args:
        table (pandas.DataFrame): Table that lacks a column of the name.
        column (object): Name that was looked for.
    Returns:
        object: The name of the closest column, without regard to capital
            letters and to spaces around it, or None when none is close.
    """
    known = {str(one).strip().lower(): one for one in table.columns}
    close = difflib.get_close_matches(str(column).strip().lower(), list(known), n=1, cutoff=0.8)
    return known[close[0]] if close else None


def _describe_missing(table, name):
    """Says that a table has no column of the name that COLUMNS gives, and what the cause may be.

    Args:
        table (pandas.DataFrame): Table that lacks the column.
        name (str): Name on the left of COLUMNS.
    Returns:
        str: One line for a message. It says so when the name is in the
            index of the table, or when a column has nearly that name.
    """
    column = COLUMNS[name]
    line = f"{_show_entry(name)} is in COLUMNS, but the table has no column named {_show_name(column)}."
    if any(isinstance(column, type(one)) and column == one for one in table.index.names if one is not None):
        return (
            f"{line} It is in the index of the table, which holds the labels of the rows. "
            "Make it a column after loading the table, with reset_index()."
        )
    close = _find_close_column(table, column)
    return line if close is None else f"{line} Did you mean {_show_name(close)}?"


def _describe_columns(table):
    """Lists the columns of a table for a message."""
    return f"The table has these columns: {_join_names(table.columns)}."


def _get_column(table, name):
    """Gets the column of a table that COLUMNS gives for a name.

    Args:
        table (pandas.DataFrame): Table that is searched, or rows of it.
        name (str): Name on the left of COLUMNS.
    Returns:
        pandas.Series: The column.
    Raises:
        ColumnError: If the table has no column of the name that COLUMNS
            gives. It is a KeyError.
    """
    column = COLUMNS[name]
    if not _has_column(table, column):
        raise ColumnError(f"{_describe_missing(table, name)} {_describe_columns(table)}")
    return table[column]


def build_table():
    """Builds a made-up table with one row per PN, ST, SL and day.

    Returns:
        pandas.DataFrame: Table with the date as dates and the PN, ST, SL and
            CT columns as categories, which is what makes the search fastest.
            It has a CT column only when COLUMNS gives CT a column of its own.
    """
    random = np.random.default_rng(1)
    days = pd.date_range("2024-07-01", "2024-10-24", freq="D")
    pairs = [(f"PN{pn}", f"ST{st}") for pn in range(6) for st in range(4)]
    rows = [(day, pn, st, f"SL{sl}") for pn, st in pairs for day in days for sl in range(3)]
    table = pd.DataFrame(rows, columns=[COLUMNS["date"], COLUMNS["pn"], COLUMNS["st"], COLUMNS["sl"]])
    kinds = random.choice(["Alpha", "Apex", "Beta", "Gamma"], len(table))
    if COLUMNS["ct"] != COLUMNS["pn"]:
        table[COLUMNS["ct"]] = kinds
    table[COLUMNS["anomalous"]] = random.random(len(table)) < 0.1
    table[COLUMNS["n"]] = random.random(len(table)) < 0.5
    table["value"] = random.integers(0, 40, len(table))
    for name in ["pn", "st", "sl", "ct"]:
        table[COLUMNS[name]] = table[COLUMNS[name]].astype("category")
    return table


# A changed name on the left of COLUMNS is reported here, before anything uses COLUMNS.
check_names(COLUMNS)

# The table that is searched. It is loaded once, when this file is imported, and it is only read after that.
# It is made up here. Load the real table in its place. The lines around it measure how long the load takes.
_load_start = time.perf_counter()
sumdf = build_table()
LOAD_SECONDS = time.perf_counter() - _load_start


def _list_values(values):
    """Lists the values of a filter.

    Args:
        values (list, str or None): What the filter holds. One value may come
            as a string, and a filter without content as None or as empty.
    Returns:
        list: The values, and an empty list when the filter has no content.
    """
    if values is None or isinstance(values, bool):
        return []
    if isinstance(values, str):
        return [values] if values else []
    return list(values)


def _mark_first_letter(column, letter):
    """Marks the rows whose value starts with a letter.

    A column of categories is matched through its few categories, which is
    much faster than taking the first letter of every row.

    Args:
        column (pandas.Series): Column of text or of categories.
        letter (str): First letter to look for.
    Returns:
        pandas.Series: True for the rows that match.
    """
    if isinstance(column.dtype, pd.CategoricalDtype):
        wanted = [value for value in column.cat.categories if str(value)[:1] == letter]
        return column.isin(wanted)
    return column.str[0] == letter


def _mark_true(column):
    """Marks the rows whose value is true.

    Args:
        column (pandas.Series): Column of booleans or of numbers. A missing
            value counts as false.
    Returns:
        pandas.Series: True for the rows whose value is true or not zero.
    """
    if pd.api.types.is_bool_dtype(column):
        return column.fillna(False).astype(bool)
    return column.notna() & column.astype(bool)


def search_table(table, sl=None, st=None, ct=None, pn=None, sort=None, a_search=False, n_search=False, dates=None,
                 max_rows=MAX_ROWS):
    """Finds the rows of the table that match every filter that has content.

    The table is only read. Each filter reads one column, for the rows that
    are still in, and keeps the positions of the rows that match. The dates
    come first, because they usually leave the fewest rows for the other
    filters to go through. A table is built only at the end, of the rows that
    are returned, so a search copies no more than those rows, however many
    columns the table has, and changing them cannot reach the table.

    Args:
        table (pandas.DataFrame): Table to search, with one row per day.
        sl (list of str, optional): SL values to keep.
        st (list of str, optional): ST values to keep.
        ct (str, optional): First letter of the CT values to keep.
        pn (list of str, optional): PN values to keep.
        sort (str, optional): Column to sort the rows by, lowest first.
        a_search (bool): Whether to keep only the anomalous rows.
        n_search (bool): Whether to keep only the rows where N is true.
        dates (list of str, optional): Days to keep, as yyyy-mm-dd.
        max_rows (int, optional): Most rows to return. All matching rows are
            returned when it is None.
    Returns:
        tuple: The matching rows as a pandas.DataFrame, cut off after
            max_rows, and the number of rows that matched as an int.
    Raises:
        KeyError: If sort is not a column of the table, or if COLUMNS gives a
            name that is not a column of the table for a filter that has
            content. The second is a ColumnError, which says what to change.
    """
    steps = []
    days = _list_values(dates)
    if days:
        if pd.api.types.is_datetime64_any_dtype(_get_column(table, "date")):
            days = pd.to_datetime(days)
        steps.append(("date", lambda column: column.isin(days)))
    for name, values in [("pn", pn), ("st", st), ("sl", sl)]:
        wanted = _list_values(values)
        if wanted:
            steps.append((name, lambda column, wanted=wanted: column.isin(wanted)))
    if ct:
        steps.append(("ct", lambda column: _mark_first_letter(column, ct)))
    steps.extend((name, _mark_true) for name, is_wanted in [("anomalous", a_search), ("n", n_search)] if is_wanted)

    positions = None
    for name, mark in steps:
        column = _get_column(table, name)
        if positions is not None:
            column = column.iloc[positions]
        is_kept = mark(column).fillna(False).to_numpy(dtype=bool)
        positions = np.flatnonzero(is_kept) if positions is None else positions[is_kept]

    count = len(table) if positions is None else len(positions)
    if sort:
        keys = table[sort] if positions is None else table[sort].iloc[positions]
        order = keys.reset_index(drop=True).sort_values(kind="stable").index.to_numpy()
        positions = order if positions is None else positions[order]
    if positions is None:
        return (table if max_rows is None else table.iloc[:max_rows]).copy(), count
    return table.take(positions if max_rows is None else positions[:max_rows]), count


def describe_count(shown, count):
    """Describes how many rows were found and how many of them are shown.

    Args:
        shown (int): Number of rows that are shown.
        count (int): Number of rows that matched.
    Returns:
        str: Text for the heading above the results.
    """
    if count == 0:
        return "No rows match this search."
    if shown < count:
        return f"Showing the first {shown:,} of {count:,} rows"
    return "1 row" if count == 1 else f"{count:,} rows"


def list_shown_columns(table):
    """Lists the columns that the table of results shows.

    A column is left out when HIDDEN_COLUMNS holds its name. The names are
    compared as text, which is how the table of results shows them, so a
    column whose name is a number is named by that number or by its text. A
    name that is not a column of the table leaves nothing out.

    Args:
        table (pandas.DataFrame): Table that is searched, or rows of it.
    Returns:
        list: The names of the columns that are shown, in their order.
    """
    hidden = {str(name) for name in _list_values(HIDDEN_COLUMNS)}
    return [column for column in table.columns if str(column) not in hidden] if hidden else list(table.columns)


def describe_unknown_hidden_columns(table):
    """Says which names in HIDDEN_COLUMNS are not columns of a table.

    Args:
        table (pandas.DataFrame): Table that is searched.
    Returns:
        list of str: One line for each such name, which says that nothing is
            left out for it, and which column may be meant. It is empty when
            every name is a column of the table.
    """
    names = {str(column) for column in table.columns}
    lines = []
    for name in _list_values(HIDDEN_COLUMNS):
        if str(name) not in names:
            close = _find_close_column(table, name)
            hint = "" if close is None else f" Did you mean {_show_name(close)}?"
            lines.append(
                f"HIDDEN_COLUMNS names {_show_name(name)}, and the table has no column of that name, so no column "
                f"is left out for it.{hint}"
            )
    return lines


def limit_rows(table):
    """Says how many rows of a table may go to the browser.

    Args:
        table (pandas.DataFrame): Table that is searched.
    Returns:
        int: MAX_ROWS, or fewer rows when the table shows so many columns
            that MAX_ROWS rows would hold more than MAX_CELLS cells. The
            columns that are left out do not count, because they do not go to
            the browser.
    """
    return max(1, min(MAX_ROWS, MAX_CELLS // max(1, len(list_shown_columns(table)))))


def _show_value(value):
    """Turns one value into a value that a grid can show.

    Args:
        value (object): Value of a cell.
    Returns:
        str, int, float, bool or None: The value when a grid can show it,
            None when it is missing or not a finite number, and its text for
            anything else, such as a date, a list or a decimal number. A
            moment at midnight is shown as its day.
    """
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, str):
        return value
    if value is None or value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, datetime.datetime) and value.time() == datetime.time(0):
        return value.strftime("%Y-%m-%d")
    return str(value)


def _show_values(column):
    """Turns the values of a column into values that a grid can show.

    Args:
        column (pandas.Series): Column of the rows to show.
    Returns:
        list: One value per row. Dates are yyyy-mm-dd text, with the time of
            day behind it when the column holds times of day.
    """
    if not pd.api.types.is_datetime64_any_dtype(column):
        return [_show_value(value) for value in column]
    filled = column.dropna()
    has_times = bool((filled != filled.dt.normalize()).any())
    text = column.dt.strftime("%Y-%m-%d %H:%M:%S" if has_times else "%Y-%m-%d")
    return [None if pd.isna(value) else value for value in text]


def list_rows(rows):
    """Lists rows as dictionaries for a grid, with dates as yyyy-mm-dd text.

    Every value becomes text, a number, True, False or None, and every name
    of a column becomes text, so that the rows can go to the browser whatever
    the table holds.

    Args:
        rows (pandas.DataFrame): Rows to show.
    Returns:
        list of dict: One dictionary per row, with the column names as keys.
            Rows without columns give one empty dictionary each.
    """
    names = [str(column) for column in rows.columns]
    if not names:
        return [{} for _ in range(len(rows))]
    values = [_show_values(rows.iloc[:, position]) for position in range(len(names))]
    return [dict(zip(names, record)) for record in zip(*values)]


def list_date_ranges(dates):
    """Joins the days that follow each other into ranges.

    Args:
        dates (list of str): Days as yyyy-mm-dd, in any order.
    Returns:
        list of tuple: The first and the last day of each range as
            yyyy-mm-dd, in order. A day on its own is a range of one day.
    """
    ranges = []
    for day in sorted({datetime.date.fromisoformat(day) for day in dates}):
        if ranges and (day - ranges[-1][1]).days == 1:
            ranges[-1][1] = day
        else:
            ranges.append([day, day])
    return [(first.isoformat(), last.isoformat()) for first, last in ranges]


def _join_some(parts, noun):
    """Joins parts for a line of the summary, and cuts the list off after MAX_LISTED parts."""
    if len(parts) <= MAX_LISTED:
        return ", ".join(parts)
    return f"{', '.join(parts[:MAX_LISTED])} and {len(parts) - MAX_LISTED:,} more {noun}"


def _show_ranges(ranges):
    """Shows each range of days as text: the day, or the first and the last day."""
    return [first if first == last else f"{first} to {last}" for first, last in ranges]


def _count_days(dates):
    """Says in words how many different days a list holds."""
    count = len(set(dates))
    return f"{count:,} {'day' if count == 1 else 'days'}"


def describe_dates(dates):
    """Describes the days of a search, as ranges where days follow each other.

    The ranges are listed when the list is at most MAX_DATES_LENGTH
    characters long. A longer list is summed up, by the number of days and
    of ranges and by the first and the last day, so that the text stays one
    line however many days were selected.

    Args:
        dates (list of str): Days as yyyy-mm-dd, in any order.
    Returns:
        str: The ranges and the number of days, or "any" without days.
    """
    ranges = list_date_ranges(dates)
    if not ranges:
        return "any"
    listed = ", ".join(_show_ranges(ranges))
    if len(listed) > MAX_DATES_LENGTH:
        return f"{_count_days(dates)} in {len(ranges):,} ranges, from {ranges[0][0]} to {ranges[-1][1]}"
    return f"{listed} ({_count_days(dates)})"


def describe_search(sl=None, st=None, ct=None, pn=None, sort=None, a_search=False, n_search=False, dates=None):
    """Describes what a search looks for, with one entry for each filter.

    The arguments are the ones of search_table.

    Returns:
        list of tuple: The name of each filter, what it is set to as text,
            and whether it has content. A filter without content says "any".
            The dates come first.
    """
    days = _list_values(dates)
    lines = [("Dates", describe_dates(days), bool(days))]
    for label, values in [("SL", sl), ("ST", st), ("PN", pn)]:
        wanted = [str(value) for value in _list_values(values)]
        lines.append((label, _join_some(wanted, "values") if wanted else "any", bool(wanted)))
    lines.append(("CT", f"starts with {ct}" if ct else "any", bool(ct)))
    lines.append(("Anomalous only", "yes" if a_search else "no", bool(a_search)))
    lines.append(("N only", "yes" if n_search else "no", bool(n_search)))
    lines.append(("Sorted by", str(sort) if sort else "nothing", bool(sort)))
    return lines


def list_choices(table, name):
    """Lists the values that one column of the table holds, for its filter.

    Args:
        table (pandas.DataFrame): Table that is searched.
        name (str): Key of the column in COLUMNS.
    Returns:
        list: The values in order, without the missing ones.
    """
    return sorted(value for value in _get_column(table, name).unique() if pd.notna(value))


def list_days(table):
    """Lists the days that the table has rows for, for the calendar.

    Args:
        table (pandas.DataFrame): Table that is searched, with its dates as
            dates or as yyyy-mm-dd text.
    Returns:
        list of str: The days as yyyy-mm-dd, in order.
    """
    days = _get_column(table, "date").drop_duplicates().dropna()
    if pd.api.types.is_datetime64_any_dtype(days):
        days = days.dt.strftime("%Y-%m-%d")
    return sorted(set(days))


def _pick_value(column):
    """Picks the first value of a column that is not missing, to show it in a message."""
    is_filled = column.notna().to_numpy()
    value = column.iloc[int(is_filled.argmax())] if is_filled.any() else None
    return value.item() if isinstance(value, np.generic) else value


def _check_days(column):
    """Lists what does not fit in the column of the days.

    Args:
        column (pandas.Series): Column that COLUMNS gives for "date".
    Returns:
        list of str: One line when the search could not match the days of the
            calendar to this column, and no line when it can.
    """
    start = f"{_show_entry('date')} is in COLUMNS, and that column holds"
    days = column.drop_duplicates().dropna()
    if not pd.api.types.is_datetime64_any_dtype(days):
        odd = [day for day in days if not (isinstance(day, str) and DAY_FORM.match(day))]
        if odd:
            fix = "It must hold dates, or text as yyyy-mm-dd. Convert it with pandas.to_datetime."
            return [f"{start} {odd[0]!r}. {fix}"]
        return []
    if days.dt.tz is not None:
        return [f"{start} dates with a time zone. Take the time zone off with dt.tz_localize(None)."]
    if (days != days.dt.normalize()).any():
        return [f"{start} times of day. The search matches whole days, so cut the times off with dt.normalize()."]
    return []


def _hold_text(column):
    """Says whether a column, or its categories, holds text."""
    values = column.cat.categories if isinstance(column.dtype, pd.CategoricalDtype) else column
    return pd.api.types.infer_dtype(values, skipna=True) in ("string", "empty")


def _hold_flags(column):
    """Says whether a column holds true and false, or numbers."""
    if pd.api.types.is_bool_dtype(column) or pd.api.types.is_numeric_dtype(column):
        return True
    kinds = ("boolean", "integer", "floating", "mixed-integer-float", "empty")
    return pd.api.types.infer_dtype(column, skipna=True) in kinds


def check_table(table):
    """Lists what does not fit between a table and COLUMNS.

    The page calls it when it starts. In another app, call it once after
    loading the table.

    Args:
        table (pandas.DataFrame): Table to search.
    Returns:
        list of str: One line for each thing that does not fit. It is empty
            when the table can be searched and shown.
    """
    if not isinstance(table, pd.DataFrame):
        return [f"The table must be a pandas.DataFrame, and it is a {type(table).__name__}."]
    problems = []
    if not table.columns.is_unique:
        repeated = sorted({str(column) for column in table.columns[table.columns.duplicated()]})
        problems.append(f"The table has more than one column named {_join_names(repeated)}.")
    problems.extend(_describe_missing(table, name) for name in NAMES if not _has_column(table, COLUMNS[name]))
    if problems:
        return problems + [_describe_columns(table)]

    problems.extend(_check_days(_get_column(table, "date")))
    column = _get_column(table, "ct")
    if not _hold_text(column):
        problems.append(
            f"{_show_entry('ct')} is in COLUMNS, and that column holds {_pick_value(column)!r}. "
            "The CT filter compares the first character of text, so the column must hold text."
        )
    for name in ["anomalous", "n"]:
        column = _get_column(table, name)
        if not _hold_flags(column):
            problems.append(
                f"{_show_entry(name)} is in COLUMNS, and that column holds {_pick_value(column)!r}. "
                "It must hold True and False, or numbers where 0 is false."
            )
    for name in RESERVED:
        if _has_column(table, name):
            problems.append(
                f"The table has a column named {_show_name(name)}. The table of results needs that name for itself, "
                "so give the column another name."
            )
    labels = table.index
    is_plain = pd.api.types.is_integer_dtype(labels) or pd.api.types.infer_dtype(labels, skipna=False) == "string"
    if not (labels.is_unique and is_plain):
        named = [name for name in labels.names if name is not None]
        fix = "Number the rows after loading the table, with reset_index(drop=True)."
        if named:
            fix = f"The index holds {_join_names(named)}. Make it columns and number the rows, with reset_index()."
        problems.append(
            "The labels of the rows must be whole numbers or text, and no two rows may share one, because a click "
            f"on View finds its row again by its label. {fix}"
        )
    return problems


def _style_when(condition, style):
    """Gives a style of the table of results the condition under which the table uses it.

    Args:
        condition (dict): Which cells get the style, as the DataTable takes
            it under "if".
        style (dict): One of the styles of the look of the page.
    Returns:
        dict: The style with its condition.
    """
    return dict(style, **{"if": condition})


def build_results(rows):
    """Builds the DataTable that shows the rows that were found.

    Every row gets an id, which is its label in the table that was searched,
    so that a click on View can say which row it was. The rows have
    NORMAL_ROW_STYLE, which is green, and the anomalous rows have
    ANOMALOUS_ROW_STYLE, which is red. The red comes from one rule for the
    whole table, and not from one rule per row. The rule reads ROW_FLAG, a
    value that every row carries and that is not shown, so that it works
    whatever the anomalous column is called. The N
    column shows N_ICON where N is true and nothing where it is not. The icon
    is a plain character, so that it needs no icon font and no markdown. A
    row counts as anomalous, and N as true, in the way that the search does.

    The columns that HIDDEN_COLUMNS names are left out: the table has no
    column for them, and their values do not go to the browser. The rows keep
    their colors and their ids when the anomalous column is left out, because
    neither is read from a column that is shown.

    Args:
        rows (pandas.DataFrame): Rows found by search_table.
    Returns:
        dash.dash_table.DataTable: The table of results.
    """
    is_anomalous = _mark_true(_get_column(rows, "anomalous"))
    has_n = _mark_true(_get_column(rows, "n"))
    anomalous, n = str(COLUMNS["anomalous"]), str(COLUMNS["n"])
    shown = list_shown_columns(rows)
    data = list_rows(rows[shown])
    for record, label, is_marked, has_icon in zip(data, rows.index, is_anomalous, has_n):
        if anomalous in record:
            record[anomalous] = "yes" if is_marked else "no"
        if n in record:
            record[n] = N_ICON if has_icon else ""
        record.update({"view": "View", "id": _show_value(label), ROW_FLAG: int(is_marked)})
    columns = [{"name": "", "id": "view"}] + [{"name": str(column), "id": str(column)} for column in shown]
    return dash_table.DataTable(
        id=f"{APP_NAME}-table", data=data, columns=columns, page_size=PAGE_SIZE, style_table=TABLE_STYLE,
        style_header=TABLE_HEADER_STYLE, style_cell=TABLE_CELL_STYLE, style_data=NORMAL_ROW_STYLE,
        style_data_conditional=[
            _style_when({"filter_query": "{" + ROW_FLAG + "} = 1"}, ANOMALOUS_ROW_STYLE),
            _style_when({"column_id": "view"}, VIEW_CELL_STYLE),
        ],
        style_cell_conditional=[_style_when({"column_id": n}, N_CELL_STYLE)],
    )


# ----------------------------------------------------------------------------------------------------------------
# The window that a click on View opens. It is a standard dbc.Modal. Its look is with the look of the page, near
# the top of the file: WINDOW_SIZE and the styles that start with WINDOW. This part holds the rest of it, down to
# show_row: build_window_content says what the window shows for a row, and find_row finds the row that was clicked.
# ----------------------------------------------------------------------------------------------------------------


def build_window_content(row):
    """Builds what the window shows for the row whose View was clicked.

    This is the place to change what the window shows. The row comes with
    its values as they are in the table, so a value is read as
    row["name of the column"]. Anything that Dash can show can go in the
    body: text, a table, a picture or a graph.

    Args:
        row (pandas.Series): The row of sumdf that was clicked.
    Returns:
        tuple: The title of the window as text, and what its body shows.
            Here the title names the row by its PN, ST, SL and day, and the
            body has one line for each column.
    """
    names = [_show_value(row[COLUMNS[name]]) for name in ["pn", "st", "sl", "date"]]
    body = []
    for column, value in row.items():
        shown = "" if _show_value(value) is None else str(_show_value(value))
        body.append(html.Div([html.B(f"{column}: ", style=WINDOW_NAME_STYLE), shown], style=WINDOW_LINE_STYLE))
    return " / ".join(str(name) for name in names), body


def build_window():
    """Builds the window that a click on View opens. It is closed until then.

    The window is the standard modal of dash-bootstrap-components: a header
    with the title and a cross that closes it, a body, and a footer with a
    Close button. It also closes with a click outside it and with the Escape
    key. The body scrolls when it is taller than the page, while the header
    and the footer stay in view.

    Returns:
        dash_bootstrap_components.Modal: The window.
    """
    title = dbc.ModalTitle(id=f"{APP_NAME}-title", style=WINDOW_TITLE_STYLE)
    header = dbc.ModalHeader(title, style=WINDOW_HEADER_STYLE)
    body = dbc.ModalBody(id=f"{APP_NAME}-row", style=WINDOW_BODY_STYLE)
    close = dbc.Button("Close", id=f"{APP_NAME}-close", color=CLOSE_BUTTON_COLOR, style=CLOSE_BUTTON_STYLE)
    footer = dbc.ModalFooter(close, style=WINDOW_FOOTER_STYLE)
    return dbc.Modal([header, body, footer], id=f"{APP_NAME}-window", is_open=False, size=WINDOW_SIZE,
                     scrollable=True, centered=True, style=WINDOW_STYLE)


class RowError(KeyError):
    """Error for a row whose View was clicked and that the table does not have.

    It is a KeyError, and it shows its message as plain text.
    """

    def __str__(self):
        return str(self.args[0])


def _read_whole_number(value):
    """Reads a whole number from a number or from its text.

    A fraction is not rounded, because the number stands for the label of a
    row, and a rounded label would be the label of another row.

    Args:
        value (object): Number, or text of a number.
    Returns:
        int or None: The whole number, and None when the value is not one.
    """
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    try:
        return int(str(value))
    except ValueError:
        return None


def find_row(table, row_id):
    """Finds the row whose View was clicked, by the id that the browser gives back.

    The id of a row is its label in the table. What shows the rows may give a
    number back as its text, or text of digits back as a number, so the id is
    first turned into the kind that the labels of the table have. check_table
    has made sure that they are whole numbers or text.

    Args:
        table (pandas.DataFrame): Table that was searched.
        row_id (int or str): Id of the row, as the browser gives it back.
    Returns:
        pandas.Series: The row.
    Raises:
        RowError: If no row of the table has that label. It is a KeyError,
            and it says what came back and what the labels are.
    """
    has_numbers = pd.api.types.is_integer_dtype(table.index)
    label = _read_whole_number(row_id) if has_numbers else str(row_id)
    if label is None or label not in table.index:
        kind = "whole numbers" if has_numbers else "text"
        raise RowError(
            f"No row of the table has the label {row_id!r}, which is the id of the row whose View was clicked. "
            f"The labels of the rows are {kind}."
        )
    return table.loc[label]


def show_row(active_cell, n_clicks, is_open):
    """Opens the window for the row whose View was clicked, and unselects the cell when the window closes.

    It is the callback of the table of results, of the Close button and of
    the window itself. The window also closes with its cross, with a click
    outside it and with the Escape key, and it reports that here through
    is_open. However it closes, the cell of the table is unselected, so that
    a second click on the same View opens the window again and the cell does
    not stay marked. All of this is one callback, because Dash does not
    allow two callbacks that set each other off. The row is found by
    find_row, whether its id comes back as a number or as text.

    Args:
        active_cell (dict): Cell of the DataTable that was clicked, with the
            id of its row and of its column.
        n_clicks (int): Number of clicks on the Close button.
        is_open (bool): Whether the window is open.
    Returns:
        tuple: Whether the window is open, its title, what its body shows,
            the cell of the table to make active and the cells to select.
    """
    changed = {one["prop_id"] for one in callback_context.triggered}
    was_closed = f"{APP_NAME}-close.n_clicks" in changed or (f"{APP_NAME}-window.is_open" in changed and not is_open)
    if was_closed:
        return False, no_update, no_update, None, []
    if f"{APP_NAME}-table.active_cell" in changed and active_cell and active_cell["column_id"] == "view":
        title, body = build_window_content(find_row(sumdf, active_cell["row_id"]))
        return True, title, body, no_update, no_update
    return no_update, no_update, no_update, no_update, no_update


# ----------------------------------------------------------------------------------------------------------------
# The rest of the page.
# ----------------------------------------------------------------------------------------------------------------


def build_dropdown(name, values, is_multi=True, label=None, is_wide=False):
    """Builds one filter of the page.

    Args:
        name (str): Name of the filter, which ends its id.
        values (list of str): Values that can be chosen.
        is_multi (bool): Whether more than one value can be chosen.
        label (str, optional): Text above the filter. It is the name when it
            is None.
        is_wide (bool): Whether the filter takes the whole width of the
            filters, with WIDE_FILTER_STYLE.
    Returns:
        dash.html.Div: The filter with its label.
    """
    dropdown = dcc.Dropdown(id=f"{APP_NAME}-{name}", options=[{"label": value, "value": value} for value in values],
                            multi=is_multi, style=DROPDOWN_STYLE)
    text = html.Label(label or name, style=FILTER_LABEL_STYLE)
    return html.Div([text, dropdown], style=WIDE_FILTER_STYLE if is_wide else FILTER_STYLE)


def build_dates(label, text, dates):
    """Builds the entry of the summary for the days of a search.

    The entry takes a line of its own, and a range of days is never broken
    over two lines. A list of ranges that is longer than MAX_DATES_LENGTH
    characters is summed up in one line. A click on that line lists every
    range, in columns, in a box that scrolls when the list is long.

    Args:
        label (str): Name of the entry.
        text (str): What describe_dates returned for the days.
        dates (list of str): Days of the search as yyyy-mm-dd.
    Returns:
        dash.html.Div or dash.html.Details: The entry.
    """
    parts = _show_ranges(list_date_ranges(dates))
    name = html.B(f"{label}: ", style=SUMMARY_NAME_STYLE)
    if not parts:
        return html.Div([name, text], style=SUMMARY_NO_DATES_STYLE)
    ranges = [html.Span(part, style=SUMMARY_RANGE_STYLE) for part in parts]
    if len(", ".join(parts)) > MAX_DATES_LENGTH:
        line = html.Summary([name, text], style=SUMMARY_DATES_LINE_STYLE)
        return html.Details([line, html.Div(ranges, style=SUMMARY_RANGES_STYLE)], style=SUMMARY_DATES_STYLE)
    listed = [name]
    for one in ranges:
        listed += [one, ", "]
    return html.Div(listed[:-1] + [f" ({_count_days(dates)})"], style=SUMMARY_DATES_STYLE)


def build_summary(lines, dates=None):
    """Builds what the top right of the page shows: what was searched for.

    Args:
        lines (list of tuple, optional): What describe_search returned. None
            before the first search.
        dates (list of str, optional): Days of the search as yyyy-mm-dd.
    Returns:
        list: One entry for each filter. The dates come first, on a line of
            their own, and a filter without content is shown in gray.
    """
    if lines is None:
        return [html.Div(NOT_SEARCHED, style=SUMMARY_HINT_STYLE)]
    label, text, _ = lines[0]
    entries = [build_dates(label, text, _list_values(dates))]
    for label, text, is_set in lines[1:]:
        name = html.B(f"{label}: ", style=SUMMARY_NAME_STYLE)
        entries.append(html.Div([name, text], style=SUMMARY_ENTRY_STYLE if is_set else SUMMARY_UNSET_STYLE))
    return entries


def build_loading(parts):
    """Wraps what a search fills, so that a spinner takes its place while the search runs.

    Dash 2.17 and later can keep the spinner to the search, and can wait a
    moment before showing it, so that a fast search does not make the page
    blink. In older versions the spinner also shows for a moment when a row
    is opened with View, because that touches the table as well.

    Args:
        parts (list): The summary and the results.
    Returns:
        dash.dcc.Loading: The parts with their spinner.
    """
    options = {}
    if "target_components" in dcc.Loading().available_properties:
        targets = {f"{APP_NAME}-searched": "children", f"{APP_NAME}-search_results": "children"}
        options = {"target_components": targets, "delay_show": 200}
    return dcc.Loading(parts, type=SPINNER_TYPE, color=SPINNER_COLOR, **options)


def build_failure(error):
    """Builds what the results show when a search stopped with an error.

    Args:
        error (Exception): The error.
    Returns:
        list: A heading, the error, and where the full report is.
    """
    return [
        html.H4("The search stopped with an error.", id=f"{APP_NAME}-heading", style=ERROR_HEADING_STYLE),
        html.Pre(f"{type(error).__name__}: {error}", id=f"{APP_NAME}-error", style=ERROR_STYLE),
        html.Div("The full report is in the window where the page was started.", style=ERROR_NOTE_STYLE),
    ]


def build_layout():
    """Builds the page: the search on the left, and on the right what was searched for and the results.

    The values of the filters, the days of the calendar and the columns to
    sort by are read from sumdf. The calendar opens on the month of the last
    day that the table has rows for. The results start with an empty table
    that is not shown, so that the callbacks of the table of results have
    their table from the start, and an app needs no setting to allow them.

    Returns:
        dash.html.Div: The page.
    Raises:
        ValueError: If sumdf and COLUMNS do not fit. The message lists
            everything that check_table found.
    """
    problems = check_table(sumdf)
    if problems:
        raise ValueError("The table and COLUMNS do not fit:\n- " + "\n- ".join(problems))
    for line in describe_unknown_hidden_columns(sumdf):
        warnings.warn(line, stacklevel=2)
    filters = [build_dropdown(name, list_choices(sumdf, name.lower())) for name in ["SL", "ST", "PN"]]
    first_letters = sorted({str(value)[0] for value in list_choices(sumdf, "ct") if str(value)})
    filters.append(build_dropdown("CT", first_letters, is_multi=False))
    filters.append(build_dropdown("sort", list(sumdf.columns), is_multi=False, label="Sort by", is_wide=True))
    checks = []
    for name, label in [("a_search", "Anomalous only"), ("n_search", "N only")]:
        checks.append(dcc.Checklist(id=f"{APP_NAME}-{name}", options=[{"label": label, "value": "on"}], value=[],
                                    style=CHECK_STYLE, inputStyle=CHECK_BOX_STYLE, labelStyle=CHECK_LABEL_STYLE))
    calendar = calendar_widget(None, None, None, None, None, list_days(sumdf), name=APP_NAME, style=CALENDAR_STYLE)
    button = dbc.Button("Search", id=f"{APP_NAME}-search_button", color=SEARCH_BUTTON_COLOR,
                        style=SEARCH_BUTTON_STYLE)
    parts = [calendar, html.Div(filters, style=FILTERS_STYLE), html.Div(checks, style=CHECKS_STYLE), button]
    search = html.Div(parts, id=f"{APP_NAME}-search", style=SEARCH_STYLE)
    searched = html.Div(build_summary(None), id=f"{APP_NAME}-searched", style=SUMMARY_STYLE)
    table = html.Div(dash_table.DataTable(id=f"{APP_NAME}-table"), style=HIDDEN_STYLE)
    results = html.Div(table, id=f"{APP_NAME}-search_results", style=RESULTS_STYLE)
    display = html.Div(build_loading([searched, results]), id=f"{APP_NAME}-display", style=DISPLAY_STYLE)
    return html.Div([html.Div([search, display], style=SPLIT_STYLE), build_window()], style=PAGE_STYLE)


def show_search_results(n_clicks, sl, st, ct, pn, sort, a_search, n_search, dates):
    """Searches the table, and shows what was searched for and what was found.

    It is the callback of the Search button. An error stops the search and
    is shown where the results go, so that a search that failed cannot be
    taken for a search that found nothing. The full report of the error is
    printed where the page was started.

    Args:
        n_clicks (int): Number of clicks on the Search button.
        sl (list of str): SL values that were chosen.
        st (list of str): ST values that were chosen.
        ct (str): First letter of the CT values that was chosen.
        pn (list of str): PN values that were chosen.
        sort (str): Column to sort by.
        a_search (list): Not empty when only anomalous rows are wanted.
        n_search (list): Not empty when only rows where N is true are wanted.
        dates (list of str): Dates selected in the calendar.
    Returns:
        tuple: What the top right shows, and what the results show: a
            heading, how long the search took, and the table when rows were
            found.
    """
    searched = no_update
    start = time.perf_counter()
    try:
        searched = build_summary(describe_search(sl, st, ct, pn, sort, a_search, n_search, dates), dates)
        rows, count = search_table(sumdf, sl, st, ct, pn, sort, a_search, n_search, dates, max_rows=limit_rows(sumdf))
        table = [build_results(rows)] if count else []
    except Exception as error:  # Every error is shown on the page, whatever its kind.
        traceback.print_exc()
        return searched, build_failure(error)
    seconds = time.perf_counter() - start
    heading = html.H4(describe_count(len(rows), count), id=f"{APP_NAME}-heading", style=HEADING_STYLE)
    note = html.Div(f"Searched {len(sumdf):,} rows in {seconds:.2f} s.", id=f"{APP_NAME}-note", style=NOTE_STYLE)
    return searched, [heading, note] + table


def connect_callbacks(app):
    """Connects the two callbacks of the page to an app.

    To put the page into an app that exists, place build_layout() where the
    page goes, and call this once with that app.

    Args:
        app (dash.Dash): App that shows the page.
    """
    app.callback(
        Output(f"{APP_NAME}-searched", "children"),
        Output(f"{APP_NAME}-search_results", "children"),
        Input(f"{APP_NAME}-search_button", "n_clicks"),
        State(f"{APP_NAME}-SL", "value"), State(f"{APP_NAME}-ST", "value"), State(f"{APP_NAME}-CT", "value"),
        State(f"{APP_NAME}-PN", "value"), State(f"{APP_NAME}-sort", "value"), State(f"{APP_NAME}-a_search", "value"),
        State(f"{APP_NAME}-n_search", "value"), State(get_dates_id(APP_NAME), "data"),
        prevent_initial_call=True,
    )(show_search_results)
    app.callback(
        Output(f"{APP_NAME}-window", "is_open"),
        Output(f"{APP_NAME}-title", "children"),
        Output(f"{APP_NAME}-row", "children"),
        Output(f"{APP_NAME}-table", "active_cell"),
        Output(f"{APP_NAME}-table", "selected_cells"),
        Input(f"{APP_NAME}-table", "active_cell"),
        Input(f"{APP_NAME}-close", "n_clicks"),
        Input(f"{APP_NAME}-window", "is_open"),
        prevent_initial_call=True,
    )(show_row)


def build_app():
    """Builds an app that shows only this page, with the Bootstrap style sheet that dbc needs.

    Returns:
        dash.Dash: The app.
    Raises:
        ValueError: If sumdf and COLUMNS do not fit, as build_layout says.
    """
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP])
    app.layout = build_layout()
    connect_callbacks(app)
    return app


if __name__ == "__main__":
    build_start = time.perf_counter()
    page = build_app()
    print(f"The table has {len(sumdf):,} rows and {len(sumdf.columns)} columns. It was loaded in {LOAD_SECONDS:.1f} s.")
    print(f"The page was built in {time.perf_counter() - build_start:.1f} s.")
    page.run(debug=False, port=PORT)
