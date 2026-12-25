"""Small app that shows the calendar and the dates selected in it.

Run this file and open the address that it prints. Select days, weeks, the
month or the year, and the line under the calendar lists what is selected.
The app reads that list from the calendar in show_dates.

Every id holds APP_NAME, so that no id can clash with one from another part
of an app. Use a name of the app's own in its place.
"""

import datetime

from dash import Dash, Input, Output, html

from date_calendar import calendar_widget, get_dates_id

APP_NAME = "calendar-example"
FIRST_DAY = datetime.date(2024, 3, 1)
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
    html.P(id=f"{APP_NAME}-selected-dates"),
])


@app.callback(Output(f"{APP_NAME}-selected-dates", "children"), Input(get_dates_id(APP_NAME), "data"))
def show_dates(dates):
    """Describes the dates that are selected in the calendar.

    Args:
        dates (list of str): Selected dates as yyyy-mm-dd, sorted.
    Returns:
        str: The number of dates, followed by the dates.
    """
    if not dates:
        return "No dates selected."
    return f"{len(dates)} selected: " + ", ".join(dates)


if __name__ == "__main__":
    app.run(debug=True)
