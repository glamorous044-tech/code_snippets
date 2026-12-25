"""Tests for date_calendar.

The calendar's logic runs in the browser as JavaScript, so most tests run it
with Node.js. They are skipped where Node.js is not installed.
"""

import calendar
import datetime
import json
import os
import shutil
import subprocess
import sys

import pytest
from dash import html

import date_calendar
from date_calendar import calendar_widget, get_dates_id

TODAY = "2026-12-23"
WEEK_ZERO = "2000-01-02"
WEEK = ["2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12"]
MONTH_TO_DATE = [f"2026-12-{day:02d}" for day in range(1, 24)]
LISTED = [
    "2026-08-15", "2026-10-05", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-04", "2026-12-08", "2026-12-09",
    "2026-12-28",
]
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

BROWSER_SCRIPT = """
const {calendarScript, datesScript, users} = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const SAME = {};
const RealDate = Date;
let clock;
global.Date = class extends RealDate {
    constructor(...args) { super(...(args.length ? args : [clock])); }
};
global.window = {dash_clientside: {no_update: SAME}, dateCalendar: {queue: {}}};
const drawCalendar = eval('(' + calendarScript + ')');
const copyDates = eval('(' + datesScript + ')');

const listParts = (part) => {
    const inside = [].concat(part.props.children || []).filter((child) => child && child.props);
    return [part].concat(...inside.map(listParts));
};
const listAll = (screen) => [].concat(...screen.body.map(listParts));
const update = (screen, steps) => {
    if (steps.length) {
        window.dateCalendar.queue[screen.state.name] = steps;
    }
    const [state, body] = drawCalendar(0, screen.state, screen.limits, screen.body);
    const dates = state === SAME ? SAME : copyDates(state, screen.dates);
    const keep = (value, old) => (value === SAME ? old : value);
    return {
        state: keep(state, screen.state), body: keep(body, screen.body), dates: keep(dates, screen.dates),
        limits: screen.limits,
        stateSent: state !== SAME, bodySent: body !== SAME, datesSent: dates !== SAME,
    };
};
const findButton = (screen, action, value) => {
    const isWanted = (part) => part.props['data-act'] === action && part.props['data-value'] === value;
    const found = listAll(screen).find(isWanted);
    if (!found) throw new Error('no button ' + action + ' ' + value);
    return found.props;
};
const click = (screen, specs) => update(screen, [].concat(specs).map((spec) => {
    const cut = (spec + ':').indexOf(':');
    const [action, value] = [spec.slice(0, cut), spec.slice(cut + 1)];
    if (action === 'drag') {
        value.split('/').forEach((day) => findButton(screen, 'day', day));
        return [action, value];
    }
    return findButton(screen, action, value).disabled ? null : [action, value];
}).filter(Boolean));
const describe = (screen) => {
    const parts = listAll(screen);
    const listAction = (action) => (
        parts.filter((part) => part.props['data-act'] === action).map((part) => part.props));
    const hasLook = (props, look) => props.className.split(' ').includes(look);
    const rows = parts.filter((part) => part.props.className === 'dc-row').map((part) => part.props.children);
    const describeDay = (day) => ({
        date: day.props['data-value'], label: day.props.children, pressed: day.props['aria-pressed'],
        open: hasLook(day.props, 'dc-open'), other: hasLook(day.props, 'dc-other'), on: hasLook(day.props, 'dc-on'),
    });
    const weeks = rows.filter((row) => row[0].props['data-act'] === 'week').map((row) => ({
        number: row[0].props.children, sunday: row[0].props['data-value'], on: hasLook(row[0].props, 'dc-on'),
        days: row.slice(1).map(describeDay),
    }));
    const picks = listAction('pick-month').concat(listAction('pick-year')).map((props) => (
        {label: props.children, disabled: Boolean(props.disabled), on: hasLook(props, 'dc-on')}));
    const readLine = (line) => [].concat(line.props.children).filter((child) => !child.props).join('');
    const help = parts.filter((part) => part.props.className === 'dc-help').map((part) => (
        part.props.children.map(readLine)));
    const head = rows.filter((row) => !row[0].props['data-act']).map((row) => row.map((cell) => cell.props.children));
    return {
        dates: screen.dates, state: screen.state,
        stateSent: screen.stateSent, bodySent: screen.bodySent, datesSent: screen.datesSent,
        title: listAction('panel').map((props) => props.children),
        head: head[0] || [],
        buttons: ['month', 'year', 'all', 'clear'].map((action) => listAction(action)[0].children),
        links: parts.filter((part) => part.type === 'A').map((part) => part.props),
        weeks: weeks, picks: picks, help: help[0] || [],
    };
};
process.stdout.write(JSON.stringify(users.map((user) => {
    clock = user.clock;
    window.dateCalendar.queue[user.state.name] = user.stale || [];
    const start = update({dates: [], state: user.state, limits: user.limits, body: user.body}, []);
    return describe(user.clicks.reduce(click, start));
})));
"""


def list_components(component):
    """List a component and every component inside it."""
    children = getattr(component, "children", None)
    nested = children if isinstance(children, list) else []
    return [component] + [found for child in nested for found in list_components(child)]


def get_data(calendar_component, part):
    """Get the data that one store of a calendar starts with."""
    stores = list_components(calendar_component)
    return next(store.data for store in stores if getattr(store, "id", {}).get("part") == part)


def get_body(calendar_component):
    """Get what the body of a calendar holds before the browser draws it."""
    parts = list_components(calendar_component)
    return next(part.children for part in parts if getattr(part, "id", {}).get("part") == "body")


def list_days(first, last):
    """List every day from first to last as yyyy-mm-dd strings."""
    start, end = (datetime.date.fromisoformat(str(day)) for day in (first, last))
    return [(start + datetime.timedelta(days=count)).isoformat() for count in range((end - start).days + 1)]


def build_calendar(month=None, year=None, min_date=None, max_date=None, doc_link=None, dates=None, **options):
    """Build a calendar for a test.

    When no dates are given, every day from min_date to max_date is
    available, from the start of 2025 to TODAY by default.
    """
    if dates is None:
        min_date, max_date = min_date or "2025-01-01", max_date or TODAY
        dates = list_days(min_date, max_date)
    options.setdefault("week_zero", WEEK_ZERO)
    return calendar_widget(month, year, min_date, max_date, doc_link, dates, **options)


def use_calendars(users, time_zone="UTC"):
    """Use several calendars and return the last screen of each.

    Args:
        users (list of dict): Each has "clicks", a list of buttons written as
            action:value, and optionally "clock", a local time, "limits" for
            build_calendar, and "stale", steps left from an earlier calendar.
        time_zone (str): Time zone of the browser.
    Returns:
        list of dict: What each calendar shows and has selected at the end.
    """
    requests = []
    for user in users:
        component = build_calendar(name="search", **user.get("limits", {}))
        request = {"clicks": user["clicks"], "clock": user.get("clock", f"{TODAY}T12:00:00")}
        request["stale"] = user.get("stale")
        request["state"], request["limits"] = get_data(component, "state"), get_data(component, "limits")
        request["body"] = get_body(component).to_plotly_json()
        requests.append(request)
    scripts = {"calendarScript": date_calendar.CALENDAR_SCRIPT, "datesScript": date_calendar.DATES_SCRIPT}
    scripts["users"] = requests
    options = {"stdout": subprocess.PIPE, "encoding": "utf-8", "env": dict(os.environ, TZ=time_zone), "check": True}
    finished = subprocess.run(["node", "-e", BROWSER_SCRIPT], input=json.dumps(scripts), **options)
    return json.loads(finished.stdout)


def use_calendar(clicks, **limits):
    """Use one calendar and return its last screen."""
    return use_calendars([{"clicks": clicks, "limits": limits}])[0]


def list_marked(screen, mark):
    """List the dates of the days on screen that carry the given mark."""
    return [day["date"] for week in screen["weeks"] for day in week["days"] if day[mark]]


@needs_node
def test_week_number_selects_its_week_from_sunday_to_saturday():
    sundays = [datetime.date(2024, 1, 7) + datetime.timedelta(weeks=count) for count in range(156)]
    users = []
    for sunday in sundays:
        limits = {"min_date": sunday - datetime.timedelta(days=14), "max_date": sunday + datetime.timedelta(days=6)}
        users.append({"clicks": [f"week:{sunday}"], "limits": limits})
    for sunday, screen in zip(sundays, use_calendars(users)):
        assert sunday.strftime("%A") == "Sunday"
        assert screen["dates"] == list_days(sunday, sunday + datetime.timedelta(days=6))


@needs_node
def test_each_month_shows_its_weeks_and_their_numbers():
    months = [(year, month) for year in range(2019, 2028) for month in range(1, 13)]
    users = []
    for year, month in months:
        last_day = datetime.date(year, month, calendar.monthrange(year, month)[1])
        users.append({"clicks": [], "limits": {"dates": list_days(last_day.replace(day=1), last_day)}})
    zero = datetime.date.fromisoformat(WEEK_ZERO)
    for (year, month), screen in zip(months, use_calendars(users)):
        rows = calendar.Calendar(firstweekday=calendar.SUNDAY).monthdatescalendar(year, month)
        shown = [[(day["date"], day["label"], day["other"]) for day in week["days"]] for week in screen["weeks"]]
        assert screen["title"] == [calendar.month_name[month], str(year), "i"]
        assert shown == [[(day.isoformat(), str(day.day), day.month != month) for day in row] for row in rows]
        assert [week["number"] for week in screen["weeks"]] == [str((row[0] - zero).days // 7) for row in rows]
        assert [week["sunday"] for week in screen["weeks"]] == [row[0].isoformat() for row in rows]


@needs_node
def test_default_week_numbers_are_gps_weeks():
    screen = use_calendar([], month=10, year=2024, dates=["2024-10-01"], week_zero=date_calendar.WEEK_ZERO)
    assert [week["number"] for week in screen["weeks"]] == ["2334", "2335", "2336", "2337", "2338"]
    assert [week["sunday"] for week in screen["weeks"]][0] == "2024-09-29"


@needs_node
def test_calendar_starts_on_the_month_of_the_last_available_day_with_nothing_selected():
    screen = use_calendar([])
    assert screen["title"] == ["December", "2026", "i"]
    assert screen["head"] == ["Week", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    assert screen["buttons"] == ["Month", "Year", "Select All Dates", "Clear Dates"]
    assert screen["dates"] == []
    assert list_marked(screen, "on") == []


@needs_node
def test_given_month_and_year_are_shown_first():
    assert use_calendar([], month=3, year=2026)["title"][:2] == ["March", "2026"]
    assert use_calendar([], month="7", year="2025")["title"][:2] == ["July", "2025"]


@needs_node
@pytest.mark.parametrize("month, year, shown", [(5, 2030, ["December", "2026"]), (11, 2020, ["January", "2025"])])
def test_given_month_outside_the_limits_is_moved_to_the_nearest_month(month, year, shown):
    assert use_calendar([], month=month, year=year)["title"][:2] == shown


@needs_node
def test_month_of_the_last_available_day_is_shown_when_the_limits_are_wider():
    screen = use_calendar([], dates=LISTED, min_date="2026-01-01", max_date="2027-06-30")
    assert screen["title"][:2] == ["December", "2026"]


@needs_node
def test_days_from_the_first_to_the_last_given_are_available():
    screen = use_calendar([], min_date="2026-12-03")
    assert list_marked(screen, "open") == list_days("2026-12-03", TODAY)
    earlier = use_calendar([], max_date="2026-11-10")
    assert earlier["title"][:2] == ["November", "2026"]
    assert list_marked(earlier, "open") == list_days("2026-11-01", "2026-11-10")


@needs_node
def test_only_listed_days_are_available():
    screen = use_calendar([], dates=LISTED)
    assert screen["title"][:2] == ["December", "2026"]
    assert list_marked(screen, "open") == LISTED[2:]
    assert list_marked(screen, "other") == ["2026-11-29", "2026-11-30", "2027-01-01", "2027-01-02"]


@needs_node
def test_listed_days_outside_the_limits_are_not_available():
    screen = use_calendar(["all"], dates=LISTED, min_date="2026-12-02", max_date="2026-12-08")
    assert list_marked(screen, "open") == ["2026-12-02", "2026-12-04", "2026-12-08"]
    assert screen["dates"] == ["2026-12-02", "2026-12-04", "2026-12-08"]


@needs_node
@pytest.mark.parametrize("click, selected", [
    ("day:2026-12-03", []),
    ("day:2026-12-28", ["2026-12-28"]),
    ("week:2026-11-29", ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-04"]),
    ("week:2026-12-13", []),
    ("drag:2026-12-09/2026-12-01", ["2026-12-01", "2026-12-02", "2026-12-04", "2026-12-08", "2026-12-09"]),
    ("month", ["2026-12-01", "2026-12-02", "2026-12-04", "2026-12-08", "2026-12-09", "2026-12-28"]),
    ("year", LISTED),
    ("all", LISTED),
])
def test_only_listed_days_can_be_selected(click, selected):
    assert use_calendar([click], dates=LISTED)["dates"] == selected


@needs_node
def test_week_number_is_marked_when_its_listed_days_are_all_selected():
    screen = use_calendar(["day:2026-12-08", "day:2026-12-09"], dates=LISTED)
    assert [week["on"] for week in screen["weeks"]] == [False, True, False, False, False]


@needs_node
def test_months_and_years_without_listed_days_cannot_be_picked():
    months = use_calendar(["panel:month"], dates=LISTED)
    assert [pick["label"] for pick in months["picks"] if not pick["disabled"]] == ["Aug", "Oct", "Nov", "Dec"]
    years = use_calendar(["panel:year"], dates=["2024-05-01", *LISTED])
    shown = [(pick["label"], pick["disabled"]) for pick in years["picks"]]
    assert shown == [("2024", False), ("2025", True), ("2026", False)]


@needs_node
def test_limits_set_the_years_that_are_listed():
    screen = use_calendar(["panel:year"], dates=LISTED, min_date="2025-03-01", max_date="2027-06-30")
    shown = [(pick["label"], pick["disabled"]) for pick in screen["picks"]]
    assert shown == [("2025", True), ("2026", False), ("2027", True)]


@needs_node
def test_days_of_other_months_are_marked():
    screen = use_calendar([])
    assert list_marked(screen, "other") == ["2026-11-29", "2026-11-30", "2027-01-01", "2027-01-02"]


@needs_node
def test_click_selects_a_day_and_second_click_unselects_it():
    screen = use_calendar(["day:2026-12-14", "day:2026-12-02", "day:2026-12-14", "day:2026-12-04"])
    assert screen["dates"] == ["2026-12-02", "2026-12-04"]
    assert list_marked(screen, "on") == screen["dates"]
    assert [day["pressed"] for week in screen["weeks"] for day in week["days"]].count("true") == 2


@needs_node
@pytest.mark.parametrize("click, limits", [("day:2026-12-25", {}), ("day:2026-12-01", {"min_date": "2026-12-03"})])
def test_day_that_is_not_available_cannot_be_selected(click, limits):
    assert use_calendar([click], **limits)["dates"] == []


@needs_node
@pytest.mark.parametrize("drag", ["drag:2026-12-03/2026-12-14", "drag:2026-12-14/2026-12-03"])
def test_drag_selects_every_day_between_its_ends_in_either_direction(drag):
    assert use_calendar([drag])["dates"] == list_days("2026-12-03", "2026-12-14")


@needs_node
def test_drag_from_a_selected_day_unselects():
    screen = use_calendar(["drag:2026-12-03/2026-12-14", "drag:2026-12-10/2026-12-05"])
    assert screen["dates"] == ["2026-12-03", "2026-12-04", "2026-12-11", "2026-12-12", "2026-12-13", "2026-12-14"]


@needs_node
def test_drag_follows_the_day_where_it_started():
    assert use_calendar(["day:2026-12-10", "drag:2026-12-10/2026-12-05"])["dates"] == []
    screen = use_calendar(["day:2026-12-05", "drag:2026-12-10/2026-12-05"])
    assert screen["dates"] == list_days("2026-12-05", "2026-12-10")


@needs_node
def test_drag_from_an_unselected_day_selects_across_selected_days():
    screen = use_calendar(["day:2026-12-08", "drag:2026-12-06/2026-12-10"])
    assert screen["dates"] == list_days("2026-12-06", "2026-12-10")


@needs_node
def test_drag_skips_days_that_are_not_available():
    assert use_calendar(["drag:2026-12-20/2026-12-26"])["dates"] == list_days("2026-12-20", TODAY)
    screen = use_calendar(["drag:2026-11-29/2026-12-05"], min_date="2026-12-03")
    assert screen["dates"] == ["2026-12-03", "2026-12-04", "2026-12-05"]


@needs_node
def test_drag_can_start_in_the_days_of_the_month_before():
    assert use_calendar(["drag:2026-11-29/2026-12-02"])["dates"] == list_days("2026-11-29", "2026-12-02")


@needs_node
def test_second_click_on_a_week_number_unselects_the_week():
    assert use_calendar(["week:2026-12-06"])["dates"] == WEEK
    assert use_calendar(["week:2026-12-06", "week:2026-12-06"])["dates"] == []


@needs_node
def test_partly_selected_week_is_completed_by_a_click_on_its_number():
    assert use_calendar(["day:2026-12-08", "week:2026-12-06"])["dates"] == WEEK


@needs_node
def test_week_that_crosses_a_month_is_selected_and_shown_in_full():
    screen = use_calendar(["week:2026-11-29"])
    assert screen["dates"] == list_days("2026-11-29", "2026-12-05")
    assert list_marked(screen, "on") == screen["dates"]
    assert [week["on"] for week in screen["weeks"]] == [True, False, False, False, False]


@needs_node
def test_week_is_selected_up_to_the_last_available_day():
    screen = use_calendar(["week:2026-12-20"])
    assert screen["dates"] == list_days("2026-12-20", TODAY)
    assert [week["on"] for week in screen["weeks"]] == [False, False, False, True, False]


@needs_node
def test_week_is_selected_from_the_first_available_day():
    screen = use_calendar(["week:2026-12-06"], min_date="2026-12-10")
    assert screen["dates"] == ["2026-12-10", "2026-12-11", "2026-12-12"]


@needs_node
def test_week_without_available_days_cannot_be_selected():
    screen = use_calendar(["week:2026-12-27"])
    assert screen["dates"] == []
    assert not any(week["on"] for week in screen["weeks"])


@needs_node
def test_month_button_selects_and_unselects_the_available_days_of_the_month():
    assert use_calendar(["month"])["dates"] == MONTH_TO_DATE
    assert use_calendar(["month", "month"])["dates"] == []
    assert use_calendar(["day:2026-12-08", "month"])["dates"] == MONTH_TO_DATE
    assert use_calendar(["month"], min_date="2026-12-10")["dates"] == list_days("2026-12-10", TODAY)


@needs_node
def test_month_button_selects_the_month_that_is_shown():
    screen = use_calendar(["week:2026-12-06", "panel:month", "pick-month:02", "month"])
    assert screen["dates"] == list_days("2026-02-01", "2026-02-28") + WEEK


@needs_node
def test_year_button_selects_and_unselects_the_available_days_of_the_year():
    limits = {"min_date": "2025-06-10"}
    assert use_calendar(["year"], **limits)["dates"] == list_days("2026-01-01", TODAY)
    assert use_calendar(["year", "year"], **limits)["dates"] == []
    earlier = use_calendar(["panel:year", "pick-year:2025", "year"], **limits)
    assert earlier["dates"] == list_days("2025-06-10", "2025-12-31")


@needs_node
def test_select_all_dates_selects_every_available_day():
    screen = use_calendar(["day:2026-12-08", "all"], min_date="2025-06-10")
    assert screen["dates"] == list_days("2025-06-10", TODAY)
    assert use_calendar(["all", "all"], min_date="2025-06-10")["dates"] == screen["dates"]


@needs_node
def test_clear_dates_unselects_everything():
    assert use_calendar(["all", "clear"])["dates"] == []


@needs_node
def test_month_in_the_title_lists_the_months_and_shows_the_one_picked():
    listed = use_calendar(["panel:month"], min_date="2026-03-15")
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    assert [pick["label"] for pick in listed["picks"]] == names
    assert [pick["label"] for pick in listed["picks"] if pick["disabled"]] == ["Jan", "Feb"]
    assert [pick["label"] for pick in listed["picks"] if pick["on"]] == ["Dec"]
    assert listed["weeks"] == []
    picked = use_calendar(["panel:month", "pick-month:05"], min_date="2026-03-15")
    assert picked["title"][:2] == ["May", "2026"]
    assert picked["picks"] == []
    assert list_marked(picked, "open") == list_days("2026-04-26", "2026-06-06")


@needs_node
def test_month_that_is_not_available_cannot_be_picked():
    screen = use_calendar(["panel:month", "pick-month:02"], min_date="2026-03-15")
    assert screen["title"][:2] == ["December", "2026"]
    assert len(screen["picks"]) == 12


@needs_node
def test_months_after_the_last_available_day_cannot_be_picked():
    screen = use_calendar(["panel:month"], max_date="2026-08-20")
    assert [pick["label"] for pick in screen["picks"] if pick["disabled"]] == ["Sep", "Oct", "Nov", "Dec"]


@needs_node
def test_year_in_the_title_lists_the_years_and_shows_the_one_picked():
    listed = use_calendar(["panel:year"], min_date="2024-06-10")
    assert [pick["label"] for pick in listed["picks"]] == ["2024", "2025", "2026"]
    assert [pick["label"] for pick in listed["picks"] if pick["on"]] == ["2026"]
    picked = use_calendar(["panel:year", "pick-year:2025"], min_date="2024-06-10")
    assert picked["title"][:2] == ["December", "2025"]
    assert picked["picks"] == []


@needs_node
@pytest.mark.parametrize("month, shown", [("07", ["July", "2025"]), ("03", ["June", "2025"])])
def test_picked_year_keeps_the_month_or_moves_it_to_the_first_available_month(month, shown):
    clicks = ["panel:month", f"pick-month:{month}", "panel:year", "pick-year:2025"]
    screen = use_calendar(clicks, min_date="2025-06-10", max_date="2026-08-20")
    assert screen["title"][:2] == shown


@needs_node
def test_picked_year_moves_the_month_to_the_last_available_month():
    clicks = ["panel:year", "pick-year:2025", "panel:month", "pick-month:11", "panel:year", "pick-year:2026"]
    screen = use_calendar(clicks, min_date="2025-06-10", max_date="2026-08-20")
    assert screen["title"][:2] == ["August", "2026"]


@needs_node
@pytest.mark.parametrize("part", ["month", "year", "info"])
def test_second_click_on_the_title_shows_the_days_again(part):
    opened = use_calendar([f"panel:{part}"])
    closed = use_calendar([f"panel:{part}", f"panel:{part}"])
    assert opened["weeks"] == []
    assert len(closed["weeks"]) == 5 and closed["picks"] == [] and closed["help"] == []


@needs_node
def test_info_button_explains_the_calendar_and_its_colors_when_there_is_no_link():
    screen = use_calendar(["panel:info"])
    assert screen["links"] == []
    assert screen["help"][-4:] == ["Available", "Available, in another month", "Not available", "Selected"]
    assert any("Drag across days" in line for line in screen["help"])
    assert any("week number" in line for line in screen["help"])


@needs_node
def test_info_button_opens_the_link_in_a_new_tab_when_there_is_one():
    screen = use_calendar([], doc_link="/docs/search.html")
    assert screen["title"] == ["December", "2026"]
    shown = [(link["children"], link["href"], link["target"]) for link in screen["links"]]
    assert shown == [("i", "/docs/search.html", "_blank")]
    assert "noopener" in screen["links"][0]["rel"]


@needs_node
def test_selection_is_kept_while_another_month_is_shown():
    screen = use_calendar(["week:2026-12-06", "panel:month", "pick-month:11", "day:2026-11-03"])
    assert screen["dates"] == ["2026-11-03"] + WEEK
    assert list_marked(screen, "on") == ["2026-11-03"]


@needs_node
def test_change_of_view_does_not_send_the_dates_again():
    for click in ["panel:month", "panel:info"]:
        screen = use_calendar(["week:2026-12-06", click])
        assert screen["stateSent"] and screen["bodySent"] and not screen["datesSent"]


@needs_node
def test_call_without_new_steps_changes_nothing():
    screen = use_calendar(["week:2026-12-06", []])
    assert screen["dates"] == WEEK
    assert not screen["bodySent"] and not screen["stateSent"]


@needs_node
def test_page_load_draws_the_calendar_without_reporting_a_change():
    for limits in [{}, {"month": 3, "year": 2026}]:
        screen = use_calendar([], **limits)
        assert screen["bodySent"] and not screen["stateSent"]


@needs_node
def test_steps_that_arrive_together_are_applied_in_order():
    assert use_calendar(["month", ["clear", "day:2026-12-02"]])["dates"] == ["2026-12-02"]
    assert use_calendar(["month", ["day:2026-12-02", "clear"]])["dates"] == []
    assert use_calendar([["drag:2026-12-01/2026-12-03", "day:2026-12-02"]])["dates"] == ["2026-12-01", "2026-12-03"]


@needs_node
def test_steps_left_from_an_earlier_calendar_are_dropped():
    stale = [["all", ""]]
    screens = use_calendars([{"clicks": [], "stale": stale}, {"clicks": ["day:2026-12-02"], "stale": stale}])
    assert [screen["dates"] for screen in screens] == [[], ["2026-12-02"]]


@needs_node
@pytest.mark.parametrize("time_zone, clock, shown", [
    ("America/New_York", "2026-12-31T23:30:00", ["December", "2026"]),
    ("Pacific/Auckland", "2027-01-01T00:30:00", ["January", "2027"]),
])
def test_calendar_without_available_days_shows_the_month_of_the_user(time_zone, clock, shown):
    user = {"clicks": ["all", "month", "week:2026-12-27", "panel:year"], "clock": clock, "limits": {"dates": []}}
    screen = use_calendars([user], time_zone)[0]
    assert screen["title"][:2] == shown
    assert screen["dates"] == [] and [pick["disabled"] for pick in screen["picks"]] == [True]


@needs_node
@pytest.mark.parametrize("sunday", ["2026-03-08", "2026-11-01"])
def test_week_of_a_clock_change_has_seven_days(sunday):
    limits = {"month": int(sunday[5:7]), "year": 2026}
    screen = use_calendars([{"clicks": [f"week:{sunday}"], "limits": limits}], "America/New_York")[0]
    assert screen["dates"] == list_days(sunday, datetime.date.fromisoformat(sunday) + datetime.timedelta(days=6))


def test_calendar_says_that_it_is_loading_until_the_browser_draws_it():
    waiting = get_body(calendar_widget(12, 2026, None, None, None, []))
    assert waiting.children == date_calendar.WAITING_TEXT == "Loading the calendar..."
    assert "clientside callbacks" in waiting.title and "Import date_calendar when the app starts" in waiting.title


def test_available_dates_are_sorted_and_listed_once():
    days = [datetime.datetime(2026, 12, 4, 8, 30), "2026-12-01", datetime.date(2026, 12, 2), "2026-12-01"]
    limits = get_data(calendar_widget(12, 2026, None, None, None, iter(days), week_zero=WEEK_ZERO), "limits")
    assert limits["available"] == ["2026-12-01", "2026-12-02", "2026-12-04"]
    assert (limits["min"], limits["max"]) == ("2026-12-01", "2026-12-04")


def test_limits_can_be_dates_or_strings():
    from_dates = calendar_widget(12, 2026, datetime.date(2026, 1, 5), datetime.datetime(2026, 12, 23, 8, 30), None, [])
    from_strings = calendar_widget(12, 2026, "2026-01-05", "2026-12-23", None, [])
    limits = get_data(from_dates, "limits")
    assert limits == get_data(from_strings, "limits")
    assert (limits["min"], limits["max"], limits["available"]) == ("2026-01-05", "2026-12-23", [])


def test_week_numbers_count_from_the_week_zero_of_the_module_by_default():
    limits = get_data(calendar_widget(12, 2026, None, None, None, []), "limits")
    assert limits["zero"] == date_calendar.WEEK_ZERO
    assert datetime.date.fromisoformat(date_calendar.WEEK_ZERO).strftime("%A") == "Sunday"


def test_month_shown_first_and_link_are_passed_to_the_browser():
    built = calendar_widget(3, 2026, None, None, "/docs/search.html", ["2026-03-04"])
    assert get_data(built, "state") == {"name": "calendar", "month": "2026-03", "panel": None, "dates": []}
    assert get_data(built, "limits")["doc"] == "/docs/search.html"
    for month, year in [(None, None), (3, None), (None, 2026)]:
        assert get_data(calendar_widget(month, year, None, None, "", []), "state")["month"] is None
    assert get_data(calendar_widget(None, None, None, None, "", []), "limits")["doc"] is None


@pytest.mark.parametrize("doc_link", [html.A("docs", href="/docs/search.html"), 5, ["/docs/search.html"], b"/docs"])
def test_doc_link_that_is_not_a_string_is_left_out_with_a_warning(doc_link):
    with pytest.warns(UserWarning, match="doc_link must be an address as a string"):
        built = calendar_widget(12, 2026, None, None, doc_link, [])
    assert get_data(built, "limits")["doc"] is None


def test_doc_link_that_is_a_string_gives_no_warning(recwarn):
    for doc_link in ["/docs/search.html", "", None]:
        calendar_widget(12, 2026, None, None, doc_link, [])
    assert [str(warning.message) for warning in recwarn if "doc_link" in str(warning.message)] == []


def test_module_docstring_marks_its_example_as_code():
    before, example = date_calendar.__doc__.split("::\n", 1)
    assert before.endswith("before the first page is served")
    assert example.startswith("\n    from date_calendar import calendar_widget, get_dates_id\n")


@pytest.mark.parametrize("arguments", [
    (12, 2026, "12/23/2026", None, None, []),
    (12, 2026, None, "2026-02-30", None, []),
    (12, 2026, "2026-12-24", "2026-12-23", None, []),
    (12, 2026, None, None, None, ["2026-12-01", "12/02/2026"]),
    (13, 2026, None, None, None, []),
    (0, 2026, None, None, None, []),
])
def test_wrong_arguments_are_rejected(arguments):
    with pytest.raises(ValueError):
        calendar_widget(*arguments)


def test_week_zero_must_be_a_sunday():
    with pytest.raises(ValueError):
        calendar_widget(12, 2026, None, None, None, [], week_zero="2000-01-03")


def test_style_is_applied_to_the_whole_calendar():
    styled = calendar_widget(12, 2026, None, None, None, [], style={"fontSize": "24px"})
    assert styled.style == {"fontSize": "24px"}
    assert styled.className == "date-calendar"


def test_two_calendars_share_no_id():
    components = []
    for name in ["search", "compare"]:
        components += list_components(calendar_widget(12, 2026, None, None, None, [], name=name))
    ids = [json.dumps(component.id, sort_keys=True) for component in components if getattr(component, "id", None)]
    assert len(ids) == 2 * 5
    assert len(set(ids)) == len(ids)


def test_every_id_of_a_calendar_holds_the_widget_and_the_name_of_the_calendar():
    components = list_components(calendar_widget(12, 2026, None, None, None, [], name="search"))
    ids = [component.id for component in components if getattr(component, "id", None)]
    assert len(ids) == 5
    assert all((one["widget"], one["calendar"]) == ("date-calendar", "search") for one in ids)
    assert sorted(one["part"] for one in ids) == ["body", "dates", "limits", "state", "trigger"]


def test_dates_are_read_from_the_id_of_the_calendar():
    built = calendar_widget(12, 2026, None, None, None, [])
    named = calendar_widget(12, 2026, None, None, None, [], name="search")
    assert built.children[0].id == get_dates_id() == get_dates_id("calendar")
    assert named.children[0].id == get_dates_id("search") != get_dates_id()
    assert built.children[0].data == []


HOST_SCRIPT = """
import json
import sys

from dash import Dash, html

sys.path.insert(0, sys.argv[1])
import date_calendar

app = Dash("host")
widget = date_calendar.calendar_widget(12, 2026, None, None, None, ["2026-12-01"])
app.layout = html.Div([html.Div(id="day"), widget])
client = app.server.test_client()
page = client.get("/").get_data(as_text=True)
callbacks = client.get("/_dash-dependencies").get_json()
served = {
    "has_calendar_script": date_calendar.CALENDAR_SCRIPT in page,
    "has_dates_script": date_calendar.DATES_SCRIPT in page,
    "is_clientside": [bool(callback["clientside_function"]) for callback in callbacks],
}
print(json.dumps(served))
"""


def test_app_serves_the_calendar_and_its_callbacks():
    # Dash gives the callbacks that a module registers to the first app that is served in a process. The app is
    # built in a process of its own, so that the test does not depend on which apps other tests served before it.
    folder = os.path.dirname(os.path.abspath(__file__))
    options = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "encoding": "utf-8", "timeout": 120}
    finished = subprocess.run([sys.executable, "-c", HOST_SCRIPT, folder], **options)
    assert finished.returncode == 0, finished.stderr
    served = json.loads(finished.stdout.splitlines()[-1])
    assert served == {"has_calendar_script": True, "has_dates_script": True, "is_clientside": [True, True]}
    for color in date_calendar.COLORS.values():
        assert color in date_calendar.CALENDAR_SCRIPT
