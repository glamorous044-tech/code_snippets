"""Small app that shows the calendar and the dates selected in it.

Run this file and open the address that it prints. The list under the
calendar is what the app receives from it, unchanged: the selected dates as
yyyy-mm-dd strings, sorted, and an empty list when nothing is selected.
show_dates reads it. set(dates) turns it into a set, and
datetime.date.fromisoformat turns one of its strings into a date.

What the calendar does:

- A click on a day selects it, and a second click unselects it.
- A drag across days selects them. A drag that starts on a selected day
  unselects them.
- A click on a week number selects that week, from Sunday to Saturday, and
  a second click unselects it. The Month and Year buttons do the same for
  the month and the year shown.
- Select All Dates selects every available day, and Clear Dates unselects
  everything.
- A click on the month or the year in the title shows another one.
- The i button explains the calendar. With a doc_link it opens that address
  in its place.

Only the days given to calendar_widget as available can be selected. Here
they run from FIRST_DAY to LAST_DAY, without three days of October 2024.
The months and years that can be shown run from FIRST_DAY to LAST_DAY too,
so the year in the title lists 2022 to 2024.

Every id holds APP_NAME, so that no id can clash with one from another part
of an app. Use a name of the app's own in its place.
"""

import datetime

from dash import Dash, Input, Output, html

from date_calendar import calendar_widget, get_dates_id

APP_NAME = "calendar-example"
PORT = 8888
FIRST_DAY = datetime.date(2022, 11, 15)
LAST_DAY = datetime.date(2024, 10, 24)
MISSING_DAYS = {"2024-10-09", "2024-10-10", "2024-10-11"}


def list_available_days():
    """Lists the days that the example treats as available.

    Returns:
        list of str: Every day from FIRST_DAY to LAST_DAY as yyyy-mm-dd,
            without MISSING_DAYS.
    """
    count = (LAST_DAY - FIRST_DAY).days + 1
    days = [(FIRST_DAY + datetime.timedelta(days=number)).isoformat() for number in range(count)]
    return [day for day in days if day not in MISSING_DAYS]


app = Dash(__name__)
app.layout = html.Div([
    calendar_widget(10, 2024, FIRST_DAY, LAST_DAY, None, list_available_days(), name=APP_NAME),
    html.P("The app receives this list:"),
    html.Pre(id=f"{APP_NAME}-selected-dates", style={"whiteSpace": "pre-wrap"}),
])


@app.callback(Output(f"{APP_NAME}-selected-dates", "children"), Input(get_dates_id(APP_NAME), "data"))
def show_dates(dates):
    """Shows the selected dates exactly as the calendar gives them.

    Args:
        dates (list of str): Selected dates as yyyy-mm-dd, sorted. The list
            is empty when nothing is selected.
    Returns:
        str: The list as Python writes it.
    """
    return repr(dates)


if __name__ == "__main__":
    app.run(debug=True, port=PORT)
