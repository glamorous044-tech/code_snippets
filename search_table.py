"""Search page for a large summary table: a fast search and a small page to try it on.

Run this file and open the address that it prints. Select dates in the
calendar, choose filters, and press Search. The rows that are anomalous are
colored, and the rows where N is true show N_ICON in the N column. A click
on View in a row opens a window with that row. The file needs
date_calendar.py next to it.

Two things say which table is searched, and both are near the top:

- COLUMNS holds the names of the table's columns.
- sumdf is the table. It is made up here. Load the real table in its place.

The values of the filters, the days of the calendar and the columns to sort
by are read from the table, so the page follows the table.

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

Four things keep the page fast with a large table:

- search_table filters the table that was loaded once, without copying it
  first, and skips a filter without content. The search is fastest when the
  date column holds dates and the SL, ST, PN and CT columns are categories,
  but it gives the same rows when they hold text.
- At most MAX_ROWS rows of what was found go to the browser.
- The DataTable shows PAGE_SIZE rows at a time.
- The callback of the View link gets only the id of the row that was
  clicked, and reads that row from the table on the server. It does not ask
  the browser to send the rows of the DataTable back.

Every id of the page holds APP_NAME, so that no id can clash with one from
another part of an app.
"""

import numpy as np
import pandas as pd
from dash import Dash, Input, Output, State, callback_context, dash_table, dcc, html, no_update

from date_calendar import calendar_widget, get_dates_id

COLUMNS = {"date": "date", "sl": "SL", "st": "ST", "pn": "PN", "ct": "CT", "anomalous": "anomalous", "n": "N"}
MAX_ROWS = 5000
PAGE_SIZE = 25
APP_NAME = "search-example"
ANOMALOUS_COLOR = "#f8d7da"
N_ICON = "\u25cf"
LINK_STYLE = {"color": "#1a5fb4", "textDecoration": "underline", "cursor": "pointer"}
HIDDEN = {"display": "none"}
SHOWN = {
    "display": "flex", "position": "fixed", "top": 0, "left": 0, "width": "100%", "height": "100%", "zIndex": 1000,
    "alignItems": "center", "justifyContent": "center", "background": "rgba(0, 0, 0, 0.5)",
}


def build_table():
    """Builds a made-up table with one row per PN, ST, SL and day.

    Returns:
        pandas.DataFrame: Table with the date as dates and the PN, ST, SL and
            CT columns as categories, which is what makes the search fastest.
    """
    random = np.random.default_rng(1)
    days = pd.date_range("2024-07-01", "2024-10-24", freq="D")
    pairs = [(f"PN{pn}", f"ST{st}") for pn in range(6) for st in range(4)]
    rows = [(day, pn, st, f"SL{sl}") for pn, st in pairs for day in days for sl in range(3)]
    table = pd.DataFrame(rows, columns=[COLUMNS["date"], COLUMNS["pn"], COLUMNS["st"], COLUMNS["sl"]])
    table[COLUMNS["ct"]] = random.choice(["Alpha", "Apex", "Beta", "Gamma"], len(table))
    table[COLUMNS["anomalous"]] = random.random(len(table)) < 0.1
    table[COLUMNS["n"]] = random.random(len(table)) < 0.5
    table["value"] = random.integers(0, 40, len(table))
    for name in ["pn", "st", "sl", "ct"]:
        table[COLUMNS[name]] = table[COLUMNS[name]].astype("category")
    return table


# The table that is searched. It is loaded once, when this file is imported, and it is only read after that.
# It is made up here. Load the real table in its place.
sumdf = build_table()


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

    The table is only read. Each filter returns a new, smaller table, so the
    table that was loaded is never changed and needs no copy. The dates come
    first, because they usually leave the fewest rows for the other filters
    to go through. Only the rows that are returned are copied at the end, so
    that changing them cannot reach the table.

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
        KeyError: If sort or a name in COLUMNS is not a column of the table.
    """
    found = table
    days = _list_values(dates)
    if days:
        if pd.api.types.is_datetime64_any_dtype(table[COLUMNS["date"]]):
            days = pd.to_datetime(days)
        found = found[found[COLUMNS["date"]].isin(days)]
    for name, values in [("pn", pn), ("st", st), ("sl", sl)]:
        wanted = _list_values(values)
        if wanted:
            found = found[found[COLUMNS[name]].isin(wanted)]
    if ct:
        found = found[_mark_first_letter(found[COLUMNS["ct"]], ct)]
    for name, is_wanted in [("anomalous", a_search), ("n", n_search)]:
        if is_wanted:
            found = found[_mark_true(found[COLUMNS[name]])]

    count = len(found)
    if sort:
        found = found.sort_values(sort, kind="stable")
    if max_rows is not None:
        found = found.head(max_rows)
    return found.copy(), count


def describe_count(shown, count):
    """Describes how many rows were found and how many of them are shown.

    Args:
        shown (int): Number of rows that are shown.
        count (int): Number of rows that matched.
    Returns:
        str: Text for the heading above the results.
    """
    if shown < count:
        return f"Showing the first {shown:,} of {count:,} rows"
    return "1 row" if count == 1 else f"{count:,} rows"


def list_rows(rows):
    """Lists rows as dictionaries for a grid, with dates as yyyy-mm-dd text.

    Args:
        rows (pandas.DataFrame): Rows to show.
    Returns:
        list of dict: One dictionary per row, with the column names as keys.
    """
    dates = {column: rows[column].dt.strftime("%Y-%m-%d") for column in rows.select_dtypes("datetime").columns}
    return rows.assign(**dates).to_dict("records")


def list_choices(table, name):
    """Lists the values that one column of the table holds, for its filter.

    Args:
        table (pandas.DataFrame): Table that is searched.
        name (str): Key of the column in COLUMNS.
    Returns:
        list: The values in order, without the missing ones.
    """
    return sorted(value for value in table[COLUMNS[name]].unique() if pd.notna(value))


def list_days(table):
    """Lists the days that the table has rows for, for the calendar.

    Args:
        table (pandas.DataFrame): Table that is searched, with its dates as
            dates or as yyyy-mm-dd text.
    Returns:
        list of str: The days as yyyy-mm-dd, in order.
    """
    days = table[COLUMNS["date"]].drop_duplicates().dropna()
    if pd.api.types.is_datetime64_any_dtype(days):
        days = days.dt.strftime("%Y-%m-%d")
    return sorted(set(days))


def build_results(rows):
    """Builds the DataTable that shows the rows that were found.

    Every row gets an id, which is its label in the table that was searched,
    so that a click on View can say which row it was. The rows are colored
    with one rule for the whole table, and not with one rule per row. The N
    column shows N_ICON where N is true and nothing where it is not. The icon
    is a plain character, so that it needs no icon font and no markdown. A
    row counts as anomalous, and N as true, in the way that the search does.

    Args:
        rows (pandas.DataFrame): Rows found by search_table.
    Returns:
        dash.dash_table.DataTable: The table of results.
    """
    flags = {
        COLUMNS["anomalous"]: _mark_true(rows[COLUMNS["anomalous"]]).map({True: "yes", False: "no"}),
        COLUMNS["n"]: _mark_true(rows[COLUMNS["n"]]).map({True: N_ICON, False: ""}),
    }
    shown = rows.assign(view="View", id=rows.index, **flags)
    columns = [{"name": "", "id": "view"}] + [{"name": column, "id": column} for column in rows.columns]
    is_anomalous = "{" + COLUMNS["anomalous"] + '} = "yes"'
    styles = [
        {"if": {"filter_query": is_anomalous}, "backgroundColor": ANOMALOUS_COLOR},
        {"if": {"column_id": "view"}, **LINK_STYLE},
    ]
    table_id = f"{APP_NAME}-table"
    centered = [{"if": {"column_id": COLUMNS["n"]}, "textAlign": "center"}]
    return dash_table.DataTable(id=table_id, data=list_rows(shown), columns=columns, page_size=PAGE_SIZE,
                                style_data_conditional=styles, style_cell_conditional=centered)


def describe_row(row):
    """Lists the values of one row for the window that View opens.

    Args:
        row (pandas.DataFrame): The one row of the table that was clicked.
    Returns:
        list of dash.html.Div: One line per column.
    """
    return [html.Div(f"{column}: {value}") for column, value in list_rows(row)[0].items()]


def build_dropdown(name, values, is_multi=True):
    """Builds one filter of the page.

    Args:
        name (str): Name of the filter, which ends its id.
        values (list of str): Values that can be chosen.
        is_multi (bool): Whether more than one value can be chosen.
    Returns:
        dash.html.Div: The filter with its label.
    """
    dropdown = dcc.Dropdown(id=f"{APP_NAME}-{name}", options=[{"label": value, "value": value} for value in values],
                            multi=is_multi)
    return html.Div([html.Label(name), dropdown], style={"width": "170px"})


def build_layout():
    """Builds the page: the calendar, the filters, the Search button, the results and the window for one row.

    The values of the filters, the days of the calendar and the columns to
    sort by are read from sumdf. The calendar opens on the month of the last
    day that the table has rows for.

    Returns:
        dash.html.Div: The page.
    """
    filters = [build_dropdown(name, list_choices(sumdf, name.lower())) for name in ["SL", "ST", "PN"]]
    first_letters = sorted({str(value)[0] for value in list_choices(sumdf, "ct") if str(value)})
    filters.append(build_dropdown("CT", first_letters, is_multi=False))
    filters.append(build_dropdown("sort", list(sumdf.columns), is_multi=False))
    for name, label in [("a_search", "Anomalous only"), ("n_search", "N only")]:
        filters.append(dcc.Checklist(id=f"{APP_NAME}-{name}", options=[{"label": label, "value": "on"}], value=[]))
    calendar = calendar_widget(None, None, None, None, None, list_days(sumdf), name=APP_NAME)
    window = html.Div([html.Div(id=f"{APP_NAME}-row"), html.Button("Close", id=f"{APP_NAME}-close")],
                      style={"background": "#fff", "padding": "20px", "minWidth": "260px"})
    return html.Div([
        html.Div([calendar, html.Div(filters)], style={"display": "flex", "gap": "30px", "alignItems": "flex-start"}),
        html.Button("Search", id=f"{APP_NAME}-search_button"),
        html.Div(id=f"{APP_NAME}-search_results"),
        html.Div(window, id=f"{APP_NAME}-window", style=HIDDEN),
    ])


def show_search_results(n_clicks, sl, st, ct, pn, sort, a_search, n_search, dates):
    """Searches the table and shows what was found. It is the callback of the Search button.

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
        list: The heading and the table of results.
    """
    rows, count = search_table(sumdf, sl, st, ct, pn, sort, a_search, n_search, dates)
    return [html.H4(describe_count(len(rows), count), id=f"{APP_NAME}-heading"), build_results(rows)]


def show_row(active_cell, n_clicks):
    """Opens the window for the row whose View was clicked, and closes it again.

    It is the callback of the table of results and of the Close button. The
    cell is unselected when the window closes, so that a second click on the
    same View opens it again.

    Args:
        active_cell (dict): Cell of the DataTable that was clicked, with the
            id of its row and of its column.
        n_clicks (int): Number of clicks on the Close button.
    Returns:
        tuple: The style of the window, its contents and the cell to select.
    """
    was_closed = callback_context.triggered[0]["prop_id"].startswith(f"{APP_NAME}-close.")
    if was_closed or not active_cell:
        return HIDDEN, no_update, None
    if active_cell["column_id"] != "view":
        return no_update, no_update, no_update
    return SHOWN, describe_row(sumdf.loc[[active_cell["row_id"]]]), no_update


def build_app():
    """Builds the app of the page and connects its two callbacks.

    Returns:
        dash.Dash: The app.
    Raises:
        ValueError: If rows of sumdf share a label. A click on View finds its
            row again by that label, so it would show another row.
    """
    if not sumdf.index.is_unique:
        raise ValueError(
            "Rows of the table share a label, so a click on View could show another row. "
            "Number the rows after loading the table, with reset_index(drop=True)."
        )
    app = Dash(__name__, suppress_callback_exceptions=True)
    app.layout = build_layout()
    app.callback(
        Output(f"{APP_NAME}-search_results", "children"),
        Input(f"{APP_NAME}-search_button", "n_clicks"),
        State(f"{APP_NAME}-SL", "value"), State(f"{APP_NAME}-ST", "value"), State(f"{APP_NAME}-CT", "value"),
        State(f"{APP_NAME}-PN", "value"), State(f"{APP_NAME}-sort", "value"), State(f"{APP_NAME}-a_search", "value"),
        State(f"{APP_NAME}-n_search", "value"), State(get_dates_id(APP_NAME), "data"),
        prevent_initial_call=True,
    )(show_search_results)
    app.callback(
        Output(f"{APP_NAME}-window", "style"),
        Output(f"{APP_NAME}-row", "children"),
        Output(f"{APP_NAME}-table", "active_cell"),
        Input(f"{APP_NAME}-table", "active_cell"),
        Input(f"{APP_NAME}-close", "n_clicks"),
        prevent_initial_call=True,
    )(show_row)
    return app


if __name__ == "__main__":
    build_app().run(debug=True)
