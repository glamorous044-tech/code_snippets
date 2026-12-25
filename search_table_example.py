"""Small search page: the calendar, a few filters, and the results in a DataTable.

Run this file and open the address that it prints. Select dates in the
calendar, choose filters, and press Search. The rows that are anomalous are
colored, and the rows where N is true show N_ICON in the N column. A click
on View in a row opens a window with that row.

Three things keep the page fast with a large table:

- search_table filters the table that was loaded once, and returns at most
  MAX_ROWS rows of what it found.
- The DataTable shows PAGE_SIZE rows at a time.
- The callback of the View link gets only the id of the row that was
  clicked, and reads that row from the table on the server. It does not ask
  the browser to send the rows of the DataTable back.

Every id holds APP_NAME, so that no id can clash with one from another part
of an app.
"""

import datetime

import numpy as np
import pandas as pd
from dash import Dash, Input, Output, State, callback_context, dash_table, dcc, html, no_update

from date_calendar import calendar_widget, get_dates_id
from search_table import COLUMNS, describe_count, list_rows, search_table

APP_NAME = "search-example"
PAGE_SIZE = 25
ANOMALOUS_COLOR = "#f8d7da"
N_ICON = "\u25cf"
LINK_STYLE = {"color": "#1a5fb4", "textDecoration": "underline", "cursor": "pointer"}
HIDDEN = {"display": "none"}
SHOWN = {
    "display": "flex", "position": "fixed", "top": 0, "left": 0, "width": "100%", "height": "100%", "zIndex": 1000,
    "alignItems": "center", "justifyContent": "center", "background": "rgba(0, 0, 0, 0.5)",
}
FIRST_DAY = datetime.date(2024, 7, 1)
LAST_DAY = datetime.date(2024, 10, 24)


def build_table():
    """Builds a made-up table with one row per PN, ST, SL and day.

    Returns:
        pandas.DataFrame: Table with the date as dates and the PN, ST, SL and
            CT columns as categories, which is what makes the search fastest.
    """
    random = np.random.default_rng(1)
    days = pd.date_range(FIRST_DAY, LAST_DAY, freq="D")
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


def build_results(rows):
    """Builds the DataTable that shows the rows that were found.

    Every row gets an id, which is its label in the table that was searched,
    so that a click on View can say which row it was. The rows are colored
    with one rule for the whole table, and not with one rule per row. The N
    column shows N_ICON where N is true and nothing where it is not. The icon
    is a plain character, so that it needs no icon font and no markdown.

    Args:
        rows (pandas.DataFrame): Rows found by search_table.
    Returns:
        dash.dash_table.DataTable: The table of results.
    """
    flags = {
        COLUMNS["anomalous"]: rows[COLUMNS["anomalous"]].map({True: "yes", False: "no"}),
        COLUMNS["n"]: rows[COLUMNS["n"]].map({True: N_ICON, False: ""}),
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


sumdf = build_table()
days = sorted(sumdf[COLUMNS["date"]].dt.strftime("%Y-%m-%d").unique())
app = Dash(__name__, suppress_callback_exceptions=True)
filters = [build_dropdown(name, sorted(sumdf[COLUMNS[name.lower()]].cat.categories)) for name in ["SL", "ST", "PN"]]
first_letters = sorted({value[0] for value in sumdf[COLUMNS["ct"]].cat.categories})
filters.append(build_dropdown("CT", first_letters, is_multi=False))
filters.append(build_dropdown("sort", [COLUMNS["date"], COLUMNS["pn"], COLUMNS["st"], "value"], is_multi=False))
for name, label in [("a_search", "Anomalous only"), ("n_search", "N only")]:
    filters.append(dcc.Checklist(id=f"{APP_NAME}-{name}", options=[{"label": label, "value": "on"}], value=[]))
window = html.Div([html.Div(id=f"{APP_NAME}-row"), html.Button("Close", id=f"{APP_NAME}-close")],
                  style={"background": "#fff", "padding": "20px", "minWidth": "260px"})
app.layout = html.Div([
    html.Div([calendar_widget(10, 2024, FIRST_DAY, LAST_DAY, None, days, name=APP_NAME), html.Div(filters)],
             style={"display": "flex", "gap": "30px", "alignItems": "flex-start"}),
    html.Button("Search", id=f"{APP_NAME}-search_button"),
    html.Div(id=f"{APP_NAME}-search_results"),
    html.Div(window, id=f"{APP_NAME}-window", style=HIDDEN),
])


@app.callback(
    Output(f"{APP_NAME}-search_results", "children"),
    Input(f"{APP_NAME}-search_button", "n_clicks"),
    State(f"{APP_NAME}-SL", "value"), State(f"{APP_NAME}-ST", "value"), State(f"{APP_NAME}-CT", "value"),
    State(f"{APP_NAME}-PN", "value"), State(f"{APP_NAME}-sort", "value"), State(f"{APP_NAME}-a_search", "value"),
    State(f"{APP_NAME}-n_search", "value"), State(get_dates_id(APP_NAME), "data"),
    prevent_initial_call=True,
)
def show_search_results(n_clicks, sl, st, ct, pn, sort, a_search, n_search, dates):
    """Searches the table and shows what was found.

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


@app.callback(
    Output(f"{APP_NAME}-window", "style"),
    Output(f"{APP_NAME}-row", "children"),
    Output(f"{APP_NAME}-table", "active_cell"),
    Input(f"{APP_NAME}-table", "active_cell"),
    Input(f"{APP_NAME}-close", "n_clicks"),
    prevent_initial_call=True,
)
def show_row(active_cell, n_clicks):
    """Opens the window for the row whose View was clicked, and closes it again.

    The cell is unselected when the window closes, so that a second click on
    the same View opens it again.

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


if __name__ == "__main__":
    app.run(debug=True)
