"""Table widget for Dash that shows a heading and a list of names with their values.

Copy this file into the app, in any folder, and call table_widget where
the table goes::

    from table_widget import table_widget

    values = {"Station": "ST3", "Day": "2024-10-06", "Files": 1204, "Note": None}
    table = table_widget("Summary", values)

The values are a dictionary, or a list of (name, value) pairs when a name
comes twice. The table has one row for each of them, in their order, with
the name on the left and the value on the right. A value is shown as its
text. A value that is None or NaN is shown as MISSING_TEXT, and a value that
is a Dash component, such as a link, is shown as it is.

The table is as wide as what it holds, and no wider than the place that it
is in. style gives it another width, such as {"width": "100%"}.

The look of the table is in one part near the top of this file, which a
comment marks. Every color and style of the table is a name there, and the
rest of the file only uses those names. The table sets its own background
and the colors of its text, so that it reads the same on a page of any
color. It takes its font from the page, and it needs no style sheet.

Run this file and open the address that it prints, which is on port PORT, to
see a table. Importing this file builds no app.

The table needs Dash 2.0 or later and nothing else. Running this file needs
Dash 2.4 or later.
"""

import numbers

from dash import Dash, html
from dash.development.base_component import Component

PORT = 8888
MISSING_TEXT = "\u2014"  # what the table shows for a value that is None or NaN: a long dash
EMPTY_TEXT = "Nothing to show."  # the one line of a table that was given no values
EXAMPLE_HEADING = "Summary"
EXAMPLE_VALUES = {
    "Station": "ST3", "Part number": "PN5", "Day": "2024-10-06", "Files": 1204, "Anomalous": "Yes", "Note": None,
}

# ----------------------------------------------------------------------------------------------------------------
# The look of the table. Every color and style of the table is a name in this part of the file, and nothing below
# it sets one. A style is the CSS of one part of the table, as a dictionary that names the CSS properties in
# camelCase.
# ----------------------------------------------------------------------------------------------------------------
# Colors.
HEADING_COLOR = "#1f2328"  # the text of the heading
HEADING_FILL_COLOR = "#f6f8fa"  # the background of the heading
NAME_COLOR = "#57606a"  # the names, and the values that are missing
VALUE_COLOR = "#1f2328"  # the values
ROW_FILL_COLOR = "#ffffff"  # the background of the rows
EDGE_COLOR = "#d0d7de"  # the border of the table, and the lines between its rows

# The parts of the table.
LINE = f"1px solid {EDGE_COLOR}"  # the border of the table, and the line between two rows
FRAME_STYLE = {  # the table as a whole. Its fontSize sets the size of the text, where 1rem is the size of the page's.
    "boxSizing": "border-box", "width": "fit-content", "maxWidth": "100%", "overflow": "hidden",
    "border": LINE, "borderRadius": "6px", "background": ROW_FILL_COLOR, "fontSize": "0.875rem", "lineHeight": 1.4,
}
TABLE_STYLE = {"width": "100%", "margin": 0, "borderCollapse": "collapse", "borderSpacing": 0}  # the rows together
HEADING_STYLE = {  # the heading, which is a band above the rows. No entry is needed to keep it above them.
    "padding": "8px 12px", "borderBottom": LINE, "background": HEADING_FILL_COLOR, "color": HEADING_COLOR,
    "fontWeight": 600, "textAlign": "left",
}
FIRST_ROW_STYLE = {}  # the first row
ROW_STYLE = {"borderTop": LINE}  # every other row, which has a line above it
NAME_STYLE = {  # the name of a row, on the left. It stays on one line, and the width keeps its column that narrow.
    "width": "1px", "padding": "6px 24px 6px 12px", "color": NAME_COLOR, "fontWeight": 400, "textAlign": "left",
    "verticalAlign": "top", "whiteSpace": "nowrap",
}
VALUE_STYLE = {  # the value of a row, on the right. A long value goes on to the next line.
    "padding": "6px 12px 6px 0", "color": VALUE_COLOR, "textAlign": "left", "verticalAlign": "top",
    "overflowWrap": "anywhere",
}
MISSING_STYLE = {"color": NAME_COLOR}  # a value that is missing, which shows MISSING_TEXT
EMPTY_STYLE = {"padding": "6px 12px", "color": NAME_COLOR, "textAlign": "left"}  # the line that shows EMPTY_TEXT

# The page that shows the example table when this file is run.
PAGE_STYLE = {"padding": "24px", "fontFamily": "system-ui, -apple-system, 'Segoe UI', Roboto, Arial, sans-serif"}
# ----------------------------------------------------------------------------------------------------------------
# The end of the look of the table.
# ----------------------------------------------------------------------------------------------------------------


def _show_value(value):
    """Turns a name or a value into what its cell shows.

    Everything but a component becomes text here, so that the table can
    always be sent to the browser, whatever kind of number or date it was
    given. A missing value gets a mark of its own and not an empty cell,
    because an empty cell cannot be told from a value that is empty text.

    Args:
        value (object): Name or value of a row.
    Returns:
        str or dash.development.base_component.Component: The value itself
            when it is a Dash component, MISSING_TEXT in its own style when
            it is None or NaN, and its text for anything else.
    """
    if isinstance(value, Component):
        return value
    is_nan = isinstance(value, numbers.Real) and value != value
    if value is None or is_nan:
        return html.Span(MISSING_TEXT, style=MISSING_STYLE)
    return str(value)


def _list_pairs(values):
    """Lists the names and the values of a table as pairs, in their order.

    Text is refused although it can be gone through, because its entries
    would be its letters, and two letters would pass for a pair.

    Args:
        values (dict or list of tuple): Names with their values, as anything
            that has items(), or as (name, value) pairs.
    Returns:
        list of tuple: One (name, value) pair per row.
    Raises:
        ValueError: If values is neither of the two, or if one of its
            entries is not a pair.
    """
    is_listed = hasattr(values, "__iter__") and not isinstance(values, (str, bytes))
    if not is_listed:
        raise ValueError(f"values must be a dictionary or a list of (name, value) pairs, not {values!r}.")
    entries = values.items() if hasattr(values, "items") else values
    pairs = []
    for entry in entries:
        if not isinstance(entry, (tuple, list)) or len(entry) != 2:
            raise ValueError(f"Every entry of values must be a (name, value) pair, and {entry!r} is not one.")
        pairs.append(tuple(entry))
    return pairs


def table_widget(heading, values, style=None):
    """Builds a small table with a heading and one row for each name and its value.

    The heading is the first row of the table, in its head, and not its
    caption. A caption is above the rows only as long as no style says
    otherwise, and the style sheet of Bootstrap puts captions below them. A
    row of the head is above the rows whatever the styles say. The heading is
    the header of both columns and the names are the headers of their rows,
    so that a screen reader says which heading and which name a value belongs
    to. The table is put in a frame, because a table whose cells share their
    borders cannot round its own corners. Every row but the first has a line
    above it, so that no line doubles the line under the heading or the
    border of the frame.

    Args:
        heading (str, optional): Heading of the table, which is shown as a
            value is. The table has no heading when it is None or empty.
        values (dict or list of tuple): Names with their values, in the
            order in which they are shown: a dictionary, one row of a pandas
            table, or a list of (name, value) pairs. A value may be text, a
            number, a date, None or a Dash component.
        style (dict, optional): CSS for the table as a whole, which is added
            to FRAME_STYLE. Its width sets the width of the table.
    Returns:
        dash.html.Div: The table in its frame. It shows EMPTY_TEXT in one
            line when there are no values.
    Raises:
        ValueError: If values is not a dictionary or a list of (name, value)
            pairs.
    """
    rows = []
    for name, value in _list_pairs(values):
        name_cell = html.Th(_show_value(name), scope="row", style=NAME_STYLE)
        value_cell = html.Td(_show_value(value), style=VALUE_STYLE)
        rows.append(html.Tr([name_cell, value_cell], style=ROW_STYLE if rows else FIRST_ROW_STYLE))
    if not rows:
        rows = [html.Tr(html.Td(EMPTY_TEXT, colSpan=2, style=EMPTY_STYLE), style=FIRST_ROW_STYLE)]
    head = []
    if heading is not None and heading != "":
        heading_cell = html.Th(_show_value(heading), colSpan=2, scope="col", style=HEADING_STYLE)
        head = [html.Thead(html.Tr(heading_cell))]
    table = html.Table(head + [html.Tbody(rows)], style=TABLE_STYLE)
    return html.Div(table, style={**FRAME_STYLE, **(style or {})})


def build_app():
    """Builds an app that shows only the example table, to see how the table looks.

    Returns:
        dash.Dash: The app.
    """
    app = Dash(__name__)
    app.layout = html.Div(table_widget(EXAMPLE_HEADING, EXAMPLE_VALUES), style=PAGE_STYLE)
    return app


if __name__ == "__main__":
    build_app().run(debug=False, port=PORT)
