"""Tests for date_calendar_example."""

import json

import date_calendar_example
from date_calendar import get_dates_id
from date_calendar_example import APP_NAME, list_available_days

TEXT_ID = f"{APP_NAME}-selected-dates"


def list_ids(component):
    """List the ids of a component of the layout and of everything inside it."""
    if isinstance(component, list):
        return [found for child in component for found in list_ids(child)]
    if not isinstance(component, dict):
        return []
    props = component.get("props", {})
    return ([props["id"]] if "id" in props else []) + list_ids(props.get("children"))


def get_layout():
    """Get the layout that the app sends to the browser."""
    return date_calendar_example.app.server.test_client().get("/_dash-layout").get_json()


def ask_for_text(dates):
    """Ask the app for the text under the calendar, as the browser does when the selection changes."""
    dates_id = get_dates_id(APP_NAME)
    request = {
        "output": f"{TEXT_ID}.children",
        "outputs": {"id": TEXT_ID, "property": "children"},
        "inputs": [{"id": dates_id, "property": "data", "value": dates}],
        "changedPropIds": [json.dumps(dates_id, sort_keys=True, separators=(",", ":")) + ".data"],
    }
    client = date_calendar_example.app.server.test_client()
    answer = client.post("/_dash-update-component", json=request).get_json()
    return answer["response"][TEXT_ID]["children"]


def test_available_days_run_from_the_first_to_the_last_day_without_the_missing_ones():
    days = list_available_days()
    assert (days[0], days[-1]) == ("2024-03-01", "2024-10-24")
    assert len(days) == 238 - 3
    assert days == sorted(set(days))
    assert not date_calendar_example.MISSING_DAYS.intersection(days)


def test_selected_dates_are_counted_and_listed():
    assert ask_for_text([]) == "No dates selected."
    assert ask_for_text(["2024-10-01", "2024-10-02"]) == "2 selected: 2024-10-01, 2024-10-02"


def test_app_shows_the_calendar_on_the_month_of_the_example():
    layout = json.dumps(get_layout(), sort_keys=True)
    assert json.dumps(get_dates_id(APP_NAME), sort_keys=True) in layout
    assert '"month": "2024-10"' in layout


def test_every_id_of_the_app_holds_its_name():
    ids = list_ids(get_layout())
    assert len(ids) == 6
    assert all(APP_NAME in json.dumps(one) for one in ids)
