"""Fast search of a large summary table, for a search callback in Dash.

search_table filters the table that was loaded once, without copying it
first. Each filter that has content narrows the rows, and a filter without
content is skipped. Use it in the callback of the search button::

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

build_results stands for the app's own code that shows the rows in its grid
or table. list_rows gives the rows as the list of dictionaries that an AG
Grid takes as rowData and a DataTable takes as data.

The names of the table's columns are in COLUMNS. The search is fastest when
the date column holds dates and the SL, ST, PN and CT columns are
categories, but it gives the same rows when they hold text.
"""

import pandas as pd

COLUMNS = {"date": "date", "sl": "SL", "st": "ST", "pn": "PN", "ct": "CT", "anomalous": "anomalous", "n": "N"}
MAX_ROWS = 5000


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
