"""Page of the search for an app that is made of pages.

Put this file in the pages folder of an app that uses Dash's pages. The
search page of search_table.py is then one of the pages of the app, at the
address PATH and under the name NAME. search_table.py and date_calendar.py
go where Python imports from, such as next to the file that starts the app,
and not in the pages folder. The app needs a Bootstrap style sheet, as every
page with dbc does.

The three lines at the end are all that the app needs. The first tells the
app about the page. The second gives the app the two callbacks of the page,
once. Without it the page shows, and Search and View do nothing. The third is
what the page shows. It is build_layout() and not build_app(): build_app
builds an app of its own, to try search_table.py without another app, and an
app cannot be the layout of a page.

The layout is built once, when the app starts. Write layout = build_layout,
without the brackets, to build it again each time the page is opened.

Needs Dash 2.5 or later, which is the first version with pages.
"""

import dash

from search_table import build_layout, connect_callbacks

PATH = "/search"
NAME = "Search"

dash.register_page(__name__, path=PATH, name=NAME)
connect_callbacks(dash.get_app())
layout = build_layout()
