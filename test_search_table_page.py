"""Tests for search_table_page: the search page as one of the pages of an app."""

import json
import os
import shutil
import subprocess
import sys

import dash
import pytest

FOLDER = os.path.dirname(os.path.abspath(__file__))
HAS_PAGES = hasattr(dash, "register_page")
pytestmark = pytest.mark.skipif(not HAS_PAGES, reason="Dash has pages from version 2.5 on.")

# The app is built in a process of its own, because a page and its callbacks stay with the first app of a process.
# It is a file of its own and not a script on the command line, because Dash's pages need the file of the app.
HOST_SCRIPT = """
import json
import sys

folder, pages = sys.argv[1], sys.argv[2]
sys.path.insert(0, folder)
import dash
from dash import Dash, html

app = Dash(__name__, use_pages=True, pages_folder=pages)
app.layout = html.Div([html.H3("An app with pages"), dash.page_container])

from test_search_table import APP_NAME, WEEK, click_cell, list_components, run_search

(page,) = dash.page_registry.values()
module = sys.modules[page["module"]]
ids = {one.id for one in list_components(page["layout"]) if isinstance(getattr(one, "id", None), str)}
client = app.server.test_client()
first_answer = client.get("/_dash-layout").status_code
heading, results = run_search(app, WEEK)
opened = click_cell(app, results["data"][1]["id"], "view").get_json()["response"]
seen = {
    "path": (page["path"], module.PATH),
    "name": (page["name"], module.NAME),
    "layout_is_a_component": hasattr(page["layout"], "to_plotly_json"),
    "has_the_form_and_the_window": {f"{APP_NAME}-search_button", f"{APP_NAME}-window"} <= ids,
    "first_answer": first_answer,
    "callbacks": sorted(part for key in app.callback_map for part in ["search_results", "window"] if part in key),
    "heading": heading,
    "rows": len(results["data"]),
    "window": opened[f"{APP_NAME}-window"],
    "page_built_no_app_of_its_own": dash.get_app() is app,
}
print(json.dumps(seen))
"""


def host_page(folder):
    """Build an app with the page in its pages folder, in a process of its own, and return the finished process.

    Args:
        folder (pathlib.Path): Empty folder for the app. It gets the file that starts the app, and a pages folder
            that holds a copy of the file of the page.
    Returns:
        subprocess.CompletedProcess: The finished process. Its last line of output is what the app saw, as JSON.
    """
    pages = folder / "pages"
    pages.mkdir()
    shutil.copyfile(os.path.join(FOLDER, "search_table_page.py"), str(pages / "search_table_page.py"))
    (folder / "app.py").write_text(HOST_SCRIPT, encoding="utf-8")
    options = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "encoding": "utf-8", "timeout": 180}
    return subprocess.run([sys.executable, "-W", "ignore", str(folder / "app.py"), FOLDER, str(pages)], **options)


def test_app_with_pages_shows_the_search_page_and_its_search_and_its_window_work(tmp_path):
    finished = host_page(tmp_path)
    assert finished.returncode == 0, finished.stderr
    seen = json.loads(finished.stdout.splitlines()[-1])
    assert seen == {
        "path": ["/search", "/search"],
        "name": ["Search", "Search"],
        "layout_is_a_component": True,
        "has_the_form_and_the_window": True,
        "first_answer": 200,
        "callbacks": ["search_results", "window"],
        "heading": "504 rows",
        "rows": 504,
        "window": {"is_open": True},
        "page_built_no_app_of_its_own": True,
    }


def test_page_gives_the_app_the_layout_of_the_search_and_not_an_app_of_its_own():
    with open(os.path.join(FOLDER, "search_table_page.py"), encoding="utf-8") as file:
        lines = [line.strip() for line in file.read().split('"""')[2].splitlines() if line.strip()]
    assert lines[-3:] == [
        "dash.register_page(__name__, path=PATH, name=NAME)",
        "connect_callbacks(dash.get_app())",
        "layout = build_layout()",
    ]
    assert "from search_table import build_layout, connect_callbacks" in lines
    assert not any("build_app" in line for line in lines)
