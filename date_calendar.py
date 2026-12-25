"""Calendar widget for Dash that selects days, weeks, months and years.

Copy this file into the app, in any folder, and import calendar_widget at
the top of a module that loads when the app starts, so that its callbacks
are registered before the first page is served::

    from date_calendar import calendar_widget, get_dates_id

    days = ["2026-12-01", "2026-12-02", "2026-12-04"]

    app.layout = html.Div([
        calendar_widget(12, 2026, "2026-12-01", "2026-12-31", "/docs/search.html", days, name="search"),
        html.Button("Search", id="search-button"),
        html.Div(id="search-results"),
    ])

    @app.callback(
        Output("search-results", "children"),
        Input("search-button", "n_clicks"),
        State(get_dates_id("search"), "data"),
    )
    def show_results(n_clicks, dates):
        return ", ".join(dates)

dates is a sorted list of yyyy-mm-dd strings, and is empty when nothing is
selected. The app can read it but must not use it as an Output, because the
widget's own callback already writes it.

Every id of a calendar is a dictionary that holds the name of the widget and
the name given to that calendar, "search" above. Give each calendar a name
that is specific to the app, so that its ids cannot clash with those of
another calendar. An id of another kind, such as "dates" or "calendar",
cannot clash with them.

Call calendar_widget once, when the layout is built. The calendar then draws
itself in the browser, so no callback has to build it again for another
month or after a click. A calendar that is built again starts with nothing
selected.

The calendar says that it is loading until the browser has drawn it. If it
stays that way, its browser code is not running: either this file was first
imported after the app had started, or clientside callbacks do not work in
the app.

The colors are in COLORS. page is the background, which also marks the days
that are not available. available and other-month mark the days that can be
selected, in the month shown and next to it. selected marks the dates that
are selected.

Needs Dash 2.0 or later and nothing else.
"""

import datetime
import json
import warnings

from dash import MATCH, Input, Output, State, clientside_callback, dcc, html

COLORS = {
    "page": "#1d3153",
    "available": "#5475ab",
    "other-month": "#c6cac5",
    "selected": "#4a28f7",
    "info": "#245dfa",
    "button": "#224182",
    "edge": "#9db3de",
    "text": "#ffffff",
}
WEEK_ZERO = "1980-01-06"
WAITING_TEXT = "Loading the calendar..."
WAITING_HINT = (
    "If this text stays, the browser code of the calendar is not running. Import date_calendar when the app "
    "starts, and check that clientside callbacks work in this app."
)

STYLE_SHEET = ".date-calendar { " + " ".join(f"--dc-{name}: {color};" for name, color in COLORS.items()) + " }" + """
.date-calendar { box-sizing: border-box; width: 22em; max-width: 100%; padding: 0.6em; background: var(--dc-page);
    color: var(--dc-text); font-size: 18px; font-weight: 700; line-height: 1.4; }
.date-calendar .dc-button { all: unset; box-sizing: border-box; background: var(--dc-fill, transparent);
    cursor: pointer; text-align: center; -webkit-user-select: none; user-select: none; }
.date-calendar .dc-button:focus-visible { outline: 0.12em solid var(--dc-text); outline-offset: -0.12em; }
.date-calendar button.dc-button:disabled { --dc-fill: transparent; cursor: default; opacity: 0.6; }
.date-calendar .dc-top { display: flex; justify-content: center; gap: 0.3em; }
.date-calendar button.dc-month, .date-calendar button.dc-year { --dc-fill: var(--dc-selected); padding: 0.1em 0.7em;
    border: 0.14em solid var(--dc-text); border-radius: 0.3em; }
.date-calendar .dc-title { display: flex; justify-content: center; align-items: center; gap: 0.25em;
    margin: 0.5em 0 0.4em; font-size: 1.5em; line-height: 1.1; }
.date-calendar .dc-info { --dc-fill: var(--dc-info); width: 1.25em; height: 1.25em; margin-left: 0.3em;
    border-radius: 0.3em; color: var(--dc-page); font-size: 0.6em; line-height: 1.25; }
.date-calendar .dc-row { display: grid; grid-template-columns: 16% repeat(7, 1fr); }
.date-calendar .dc-head { padding-bottom: 0.2em; text-align: center; }
.date-calendar .dc-weeks { position: relative; }
.date-calendar .dc-weeks::before { content: ""; position: absolute; top: -0.1em; bottom: -0.1em;
    left: calc(16% - 0.2em); width: 0.2em; border-radius: 0.1em; background: var(--dc-text); pointer-events: none; }
.date-calendar button.dc-week { padding-right: 0.2em; overflow: hidden; }
.date-calendar button.dc-day:not(.dc-open) { cursor: default; }
.date-calendar .dc-week, .date-calendar .dc-open, .date-calendar .dc-pick-month, .date-calendar .dc-pick-year {
    --dc-fill: var(--dc-available); }
.date-calendar .dc-open.dc-other { --dc-fill: var(--dc-other-month); }
.date-calendar .dc-on:not(.dc-removing), .date-calendar .dc-open.dc-adding { --dc-fill: var(--dc-selected); }
.date-calendar .dc-pick { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.3em; max-height: 9em;
    overflow-y: auto; }
.date-calendar button.dc-pick-month, .date-calendar button.dc-pick-year { padding: 0.3em 0; }
.date-calendar .dc-help { font-size: 0.8em; font-weight: 400; }
.date-calendar .dc-help > div { margin-bottom: 0.5em; }
.date-calendar .dc-key { display: inline-block; width: 1em; height: 1em; margin-right: 0.4em;
    border: 1px solid var(--dc-edge); background: var(--dc-fill, transparent); vertical-align: -0.15em; }
.date-calendar .dc-bottom { display: flex; flex-wrap: wrap; gap: 0.4em; margin-top: 0.9em; }
.date-calendar button.dc-all, .date-calendar button.dc-clear { --dc-fill: var(--dc-button); padding: 0.25em 0.7em;
    border: 0.1em solid var(--dc-edge); border-radius: 0.5em; font-size: 0.9em; }
.date-calendar button.dc-all::before, .date-calendar button.dc-clear::before { content: ""; display: inline-block;
    box-sizing: border-box; width: 0.9em; height: 0.9em; margin-right: 0.4em; vertical-align: -0.1em; }
.date-calendar button.dc-all::before { border: 0.12em solid var(--dc-text); border-top-width: 0.3em;
    border-radius: 0.15em; }
.date-calendar button.dc-clear::before { border-radius: 50%;
    background: linear-gradient(var(--dc-button), var(--dc-button)) center / 55% 0.16em no-repeat var(--dc-text); }
@media (hover: hover) {
    .date-calendar button.dc-open:hover, .date-calendar button.dc-week:hover,
    .date-calendar button.dc-pick-month:not(:disabled):hover, .date-calendar button.dc-pick-year:hover {
        box-shadow: inset 0 0 0 0.14em var(--dc-selected); }
    .date-calendar button.dc-on:hover { box-shadow: inset 0 0 0 0.14em var(--dc-text); }
    .date-calendar button.dc-part:hover { text-decoration: underline; }
    .date-calendar button.dc-month:hover, .date-calendar button.dc-year:hover, .date-calendar .dc-info:hover,
    .date-calendar button.dc-all:hover, .date-calendar button.dc-clear:hover { filter: brightness(1.2); }
}
"""

SETUP_SCRIPT = """
        const sheet = document.createElement('style');
        sheet.textContent = STYLE_SHEET;
        document.head.appendChild(sheet);

        const findButton = (target) => {
            const button = target && target.closest ? target.closest('.date-calendar button[data-act]') : null;
            return button && !button.disabled ? button : null;
        };
        const findRoot = (name) => Array.from(document.querySelectorAll('.date-calendar')).find(
            (root) => root.getAttribute('data-calendar') === name);
        const readButton = (button) => ({
            name: button.closest('.date-calendar').getAttribute('data-calendar'),
            action: button.getAttribute('data-act'),
            value: button.getAttribute('data-value'),
        });
        const isSame = (button, press) => {
            const read = button ? readButton(button) : {};
            return read.name === press.name && read.action === press.action && read.value === press.value;
        };
        const keepFocus = (press) => {
            const isPick = press.action.indexOf('pick-') === 0;
            const target = isPick ? {name: press.name, action: 'panel', value: press.action.slice(5)} : press;
            const end = performance.now() + 1000;
            const look = () => {
                const root = findRoot(press.name);
                const isLost = !document.activeElement || document.activeElement === document.body;
                const buttons = Array.from(isLost && root ? root.querySelectorAll('button[data-act]') : []);
                const button = buttons.find((one) => isSame(one, target));
                if (button) {
                    button.focus({preventScroll: true});
                } else if (performance.now() < end) {
                    requestAnimationFrame(look);
                }
            };
            if (isSame(findButton(document.activeElement), press)) {
                requestAnimationFrame(look);
            }
        };
        const sendStep = (press, action, value) => {
            const queue = window.dateCalendar.queue;
            queue[press.name] = (queue[press.name] || []).concat([[action, value]]);
            keepFocus(press);
            findRoot(press.name).querySelector('button.dc-trigger').click();
        };

        let press = null;
        let handled = null;
        const paintDrag = (isShown) => {
            const root = findRoot(press.name);
            const [from, to] = [press.value, press.last].sort();
            Array.from(root ? root.querySelectorAll('button.dc-day') : []).forEach((button) => {
                const day = button.getAttribute('data-value');
                const inside = isShown && day >= from && day <= to && button.classList.contains('dc-open');
                button.classList.toggle('dc-adding', inside && !press.isOn);
                button.classList.toggle('dc-removing', inside && press.isOn);
            });
        };
        document.addEventListener('mousedown', (event) => {
            const button = event.button === 0 ? findButton(event.target) : null;
            press = button ? readButton(button) : null;
            if (press) {
                Object.assign(press, {last: press.value, isOn: button.classList.contains('dc-on')});
            }
        });
        document.addEventListener('mouseover', (event) => {
            const isDrag = press && press.action === 'day';
            const read = isDrag && findButton(event.target) ? readButton(findButton(event.target)) : {};
            if (press && !(event.buttons & 1)) {
                paintDrag(false);
                press = null;
            } else if (isDrag && read.name === press.name && read.action === 'day') {
                press.last = read.value;
                paintDrag(true);
            }
        });
        document.addEventListener('mouseup', (event) => {
            const done = press;
            if (!done) {
                return;
            }
            paintDrag(false);
            press = null;
            if (done.action === 'day' && done.last !== done.value) {
                sendStep(done, 'drag', done.value + '/' + done.last);
            } else if (isSame(findButton(event.target), done)) {
                handled = Object.assign(done, {time: performance.now()});
                sendStep(done, done.action, done.value);
            }
        });
        document.addEventListener('click', (event) => {
            const button = findButton(event.target);
            if (!button) {
                return;
            }
            const isRecent = handled && performance.now() - handled.time < 1000;
            const isRepeat = event.detail > 0 && isRecent && isSame(button, handled);
            handled = null;
            if (!isRepeat) {
                const read = readButton(button);
                sendStep(read, read.action, read.value);
            }
        });
"""

CALENDAR_SCRIPT = """function(clicks, state, limits, body) {
    const same = window.dash_clientside.no_update;
    const isDrawn = Array.isArray(body);
    if (!window.dateCalendar) {
        window.dateCalendar = {queue: {}};
        SETUP_SCRIPT
    }
    const steps = (isDrawn && window.dateCalendar.queue[state.name]) || [];
    window.dateCalendar.queue[state.name] = [];
    if (isDrawn && !steps.length) {
        return [same, same];
    }

    const DAY = 86400000;
    const toIso = (ms) => new Date(ms).toISOString().slice(0, 10);
    const toMs = (day) => Date.parse(day + 'T00:00:00Z');
    const toSunday = (day) => toMs(day) - new Date(toMs(day)).getUTCDay() * DAY;
    const listDays = (first, last) => {
        const count = Math.max(0, Math.round((toMs(last) - toMs(first)) / DAY) + 1);
        return Array.from({length: count}, (_, number) => toIso(toMs(first) + number * DAY));
    };
    const getMonthEnd = (month) => {
        const [year, number] = month.split('-').map(Number);
        return toIso(Date.UTC(year, number, 0));
    };

    const now = new Date();
    const today = toIso(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
    const open = limits.available;
    const openDays = new Set(open);
    const isOpen = (day) => openDays.has(day);
    const listOpen = (first, last) => open.filter((day) => day >= first && day <= last);
    const hasOpen = (start) => open.some((day) => day.startsWith(start));
    const firstMonth = (limits.min || today).slice(0, 7);
    const lastMonth = (limits.max || today).slice(0, 7);
    const startMonth = (open[open.length - 1] || lastMonth).slice(0, 7);
    const limitMonth = (month) => [firstMonth, month, lastMonth].sort()[1];

    const selected = new Set(state.dates);
    const next = Object.assign({}, state, {month: limitMonth(state.month || startMonth)});
    const setAll = (days, isOn) => days.forEach((day) => (isOn ? selected.add(day) : selected.delete(day)));
    const toggle = (days) => setAll(days, !(days.length && days.every((day) => selected.has(day))));
    const showMonth = (month) => Object.assign(next, {month: limitMonth(month), panel: null});
    const actions = {
        day: (day) => toggle(listOpen(day, day)),
        drag: (range) => {
            const ends = range.split('/');
            const [first, last] = ends.slice().sort();
            setAll(listOpen(first, last), !selected.has(ends[0]));
        },
        week: (sunday) => toggle(listOpen(sunday, toIso(toMs(sunday) + 6 * DAY))),
        month: () => toggle(listOpen(next.month + '-01', getMonthEnd(next.month))),
        year: () => toggle(listOpen(next.month.slice(0, 4) + '-01-01', next.month.slice(0, 4) + '-12-31')),
        all: () => setAll(open, true),
        clear: () => selected.clear(),
        panel: (panel) => Object.assign(next, {panel: next.panel === panel ? null : panel}),
        'pick-month': (number) => showMonth(next.month.slice(0, 5) + number),
        'pick-year': (one) => showMonth(one + next.month.slice(4)),
    };
    steps.forEach(([action, value]) => actions[action](value));
    next.dates = Array.from(selected).sort();

    const make = (type, props) => ({namespace: 'dash_html_components', type: type, props: props});
    const makeDiv = (look, children) => make('Div', {className: look, children: children});
    const makeButton = (action, value, label, look, props) => make('Button', Object.assign({
        children: label,
        className: ['dc-button', 'dc-' + action].concat(look || []).filter(Boolean).join(' '),
        type: 'button',
        'data-act': action,
        'data-value': value,
    }, props));
    const nameMonth = (month, length) => new Date(toMs(month + '-01')).toLocaleDateString(
        'en-US', {month: length, timeZone: 'UTC'});
    const year = next.month.slice(0, 4);

    const showDays = () => {
        const labels = ['Week', 'Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
        const weeks = [];
        for (let sunday = toSunday(next.month + '-01'); toIso(sunday) <= getMonthEnd(next.month); sunday += 7 * DAY) {
            const week = listDays(toIso(sunday), toIso(sunday + 6 * DAY));
            const open = week.filter(isOpen);
            const isWhole = open.length > 0 && open.every((day) => selected.has(day));
            const number = Math.floor((sunday - toMs(limits.zero)) / (7 * DAY));
            const days = week.map((day) => {
                const look = [
                    isOpen(day) ? 'dc-open' : '',
                    day.slice(0, 7) === next.month ? '' : 'dc-other',
                    selected.has(day) ? 'dc-on' : '',
                ];
                const props = {title: day, 'aria-pressed': String(selected.has(day))};
                return makeButton('day', day, String(Number(day.slice(8))), look, props);
            });
            const weekButton = makeButton('week', week[0], String(number), isWhole ? 'dc-on' : '');
            weeks.push(makeDiv('dc-row', [weekButton].concat(days)));
        }
        return makeDiv('dc-days', [
            makeDiv('dc-row', labels.map((label) => makeDiv('dc-head', label))),
            makeDiv('dc-weeks', weeks),
        ]);
    };
    const showMonths = () => makeDiv('dc-pick', Array.from({length: 12}, (_, index) => {
        const month = year + '-' + String(index + 1).padStart(2, '0');
        const look = month === next.month ? 'dc-on' : '';
        const props = {disabled: !hasOpen(month)};
        return makeButton('pick-month', month.slice(5), nameMonth(month, 'short'), look, props);
    }));
    const showYears = () => {
        const firstYear = Number(firstMonth.slice(0, 4));
        const count = Number(lastMonth.slice(0, 4)) - firstYear + 1;
        const years = Array.from({length: count}, (_, index) => String(firstYear + index));
        const makeYear = (one) => {
            const look = one === year ? 'dc-on' : '';
            return makeButton('pick-year', one, one, look, {disabled: !hasOpen(one)});
        };
        return makeDiv('dc-pick', years.map(makeYear));
    };
    const showHelp = () => {
        const lines = [
            'Click a day to select it. Click it again to unselect it.',
            'Drag across days to select them. Start on a selected day to unselect them.',
            'Click a week number to select that week. Month and Year select the month and the year shown.',
            'Click the month or the year in the title to show another one.',
        ];
        const keys = [
            ['dc-open', 'Available'],
            ['dc-open dc-other', 'Available, in another month'],
            ['', 'Not available'],
            ['dc-on', 'Selected'],
        ];
        const makeKey = ([look, text]) => makeDiv('', [make('Span', {className: 'dc-key ' + look}), text]);
        return makeDiv('dc-help', lines.map((line) => makeDiv('', line)).concat(keys.map(makeKey)));
    };
    const showPanel = {month: showMonths, year: showYears, info: showHelp}[next.panel] || showDays;
    const link = {children: 'i', className: 'dc-button dc-info', title: 'How to use the calendar'};
    const linkTarget = {href: limits.doc, target: '_blank', rel: 'noopener noreferrer'};
    const info = limits.doc
        ? make('A', Object.assign(link, linkTarget))
        : makeButton('panel', 'info', 'i', 'dc-info', {title: 'How to select dates'});

    return [steps.length ? next : same, [
        makeDiv('dc-top', [makeButton('month', '', 'Month'), makeButton('year', '', 'Year')]),
        makeDiv('dc-title', [
            makeButton('panel', 'month', nameMonth(next.month, 'long'), 'dc-part', {title: 'Show another month'}),
            makeButton('panel', 'year', year, 'dc-part', {title: 'Show another year'}),
            info,
        ]),
        showPanel(),
        makeDiv('dc-bottom', [makeButton('all', '', 'Select All Dates'), makeButton('clear', '', 'Clear Dates')]),
    ]];
}""".replace("SETUP_SCRIPT", SETUP_SCRIPT).replace("STYLE_SHEET", json.dumps(STYLE_SHEET))

DATES_SCRIPT = """function(state, dates) {
    return state.dates.join() === dates.join() ? window.dash_clientside.no_update : state.dates;
}"""


def _build_id(part, name):
    """Builds the id of one part of a calendar.

    Every id is a dictionary that holds the widget and the calendar's name,
    so it cannot clash with ids in the app or in other calendars.

    Args:
        part (str): Name of the part.
        name (str): Name of the calendar, or MATCH in a callback.
    Returns:
        dict: The id.
    """
    return {"widget": "date-calendar", "calendar": name, "part": part}


def _format_date(value):
    """Formats a date as yyyy-mm-dd.

    Args:
        value (str or datetime.date): Date to format.
    Returns:
        str: The date.
    Raises:
        ValueError: If value is not a date in the form yyyy-mm-dd.
    """
    return datetime.date.fromisoformat(str(value)[:10]).isoformat()


def get_dates_id(name="calendar"):
    """Gets the id of the store that holds the selected dates.

    Args:
        name (str): Name of the calendar.
    Returns:
        dict: Id to use in the app's callbacks, with the property "data".
    """
    return _build_id("dates", name)


def calendar_widget(month, year, min_date, max_date, doc_link, dates, name="calendar", week_zero=WEEK_ZERO, style=None):
    """Builds a calendar that selects days, weeks, months and years together.

    A click on a day selects or unselects it, and a drag across days selects
    or unselects them together. A click on a week number does the same for
    that week, from Sunday to Saturday, and the Month and Year buttons for
    the month and the year shown. A click on the month or the year in the
    title shows another one. Only the available days can be selected.

    The browser handles the mouse itself and hands each click or drag to one
    Dash callback, because Dash reports clicks but not drags. It acts when
    the mouse button is released and puts the keyboard focus back after a
    redraw, because some Dash versions build every button again on each
    redraw, which would lose a fast click and the focus. That callback
    draws the calendar as one piece, because Dash updates separate outputs
    one by one, which made each click about five times slower on Dash 2. A
    second callback copies the dates to the store that the app reads. The
    first one cannot do that, because it also runs when the page loads, and
    Dash would then skip the app's own callbacks on the dates at that time.

    Until the first callback has run, the calendar holds a line that says it
    is loading. The line stays when that callback never runs, so that this
    shows on the page and not as an empty space.

    Args:
        month (int, optional): Month shown first, from 1 to 12. The month of
            the last available day is shown when month or year is None.
        year (int, optional): Year shown first.
        min_date (str or datetime.date, optional): First day of the calendar.
            Earlier days are not available and earlier months cannot be
            shown. It is the first of dates when it is None.
        max_date (str or datetime.date, optional): Last day of the calendar,
            in the same way. It is the last of dates when it is None.
        doc_link (str, optional): Address that the i button opens in a new
            tab. The button explains the calendar itself when it is None. A
            value that is not a string is left out with a warning, because
            it cannot be an address.
        dates (iterable of str or datetime.date): Days that are available,
            as yyyy-mm-dd, in any order.
        name (str): Name of this calendar, unique within the app. Every id
            of the calendar holds it.
        week_zero (str or datetime.date): Sunday on which week 0 starts. The
            week numbers count from there. The default gives GPS weeks.
        style (dict, optional): CSS for the whole calendar. Its fontSize sets
            the size of the calendar.
    Returns:
        dash.html.Div: The calendar.
    Raises:
        ValueError: If a date is not in the form yyyy-mm-dd, if month is not
            from 1 to 12, if min_date is after max_date, or if week_zero is
            not a Sunday.
    """
    zero = _format_date(week_zero)
    weekday = datetime.date.fromisoformat(zero).strftime("%A")
    if weekday != "Sunday":
        raise ValueError(f"week_zero must be a Sunday, and {zero} is a {weekday}")
    first_day = None if min_date is None else _format_date(min_date)
    last_day = None if max_date is None else _format_date(max_date)
    if first_day and last_day and first_day > last_day:
        raise ValueError(f"min_date {first_day} is after max_date {last_day}")
    if month is not None and not 1 <= int(month) <= 12:
        raise ValueError(f"month must be from 1 to 12, not {month}")

    listed = sorted({_format_date(day) for day in dates})
    available = [day for day in listed if (first_day or day) <= day <= (last_day or day)]
    ends = available or [None]
    limits = {"available": available, "min": first_day or ends[0], "max": last_day or ends[-1], "zero": zero}
    if doc_link is not None and not isinstance(doc_link, str):
        kind = type(doc_link).__name__
        message = f"doc_link must be an address as a string. This one is of type {kind}, so it is left out."
        warnings.warn(message, stacklevel=2)
        doc_link = None
    limits["doc"] = doc_link or None
    shown = None if month is None or year is None else f"{int(year):04d}-{int(month):02d}"
    state = {"name": name, "month": shown, "panel": None, "dates": []}
    waiting = html.Div(WAITING_TEXT, className="dc-waiting", title=WAITING_HINT)
    parts = [
        dcc.Store(id=get_dates_id(name), data=[]),
        dcc.Store(id=_build_id("state", name), data=state),
        dcc.Store(id=_build_id("limits", name), data=limits),
        html.Button(id=_build_id("trigger", name), className="dc-trigger", style={"display": "none"}),
        html.Div(waiting, id=_build_id("body", name)),
    ]
    return html.Div(parts, className="date-calendar", style=style, **{"data-calendar": name})


clientside_callback(
    CALENDAR_SCRIPT,
    Output(_build_id("state", MATCH), "data"),
    Output(_build_id("body", MATCH), "children"),
    Input(_build_id("trigger", MATCH), "n_clicks"),
    State(_build_id("state", MATCH), "data"),
    State(_build_id("limits", MATCH), "data"),
    State(_build_id("body", MATCH), "children"),
    prevent_initial_call=False,
)

clientside_callback(
    DATES_SCRIPT,
    Output(_build_id("dates", MATCH), "data"),
    Input(_build_id("state", MATCH), "data"),
    State(_build_id("dates", MATCH), "data"),
    prevent_initial_call=True,
)
