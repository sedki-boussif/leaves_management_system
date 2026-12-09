"""
The month grid the request screen is picked from.

The screen renders whatever this returns: one cell per day, already
carrying everything the template has to show — whether the day counts,
why it does not, whether the employee is already on leave then, and
where it sits in the range being chosen.

The point of building it here is that *whether a day counts* is answered
by `services.balance.non_working_reason`, the same function
`calculate_leave_days` uses. A template that tested `weekday == 6` for
itself would be a second definition of the working week, and the day the
company starts closing on Saturday the calendar and the day count would
disagree.
"""

from calendar import monthrange
from datetime import date, timedelta

from django.utils import timezone

from ..models import ACTIVE_STATUSES, LeaveStatus
from . import balance

#: Monday first, like both mockups. The grid shows the two-letter form —
#: seven columns at 375 px leave no room for "lundi" — with the full name
#: as the column header's title, so a screen reader reads the word.
WEEKDAY_ABBR = ['lu', 'ma', 'me', 'je', 've', 'sa', 'di']
WEEKDAY_NAMES = [
    'lundi',
    'mardi',
    'mercredi',
    'jeudi',
    'vendredi',
    'samedi',
    'dimanche',
]


def month_bounds(year, month):
    """The first and last day of a month."""
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def shift_month(year, month, offset):
    """(year, month) moved by `offset` months."""
    index = (year * 12 + (month - 1)) + offset
    return index // 12, index % 12 + 1


def parse_month(raw, default=None):
    """
    'YYYY-MM' from the page, or `default` when it is missing or absurd.

    A hand-edited or stale value must show a month, not raise: this is a
    URL parameter, and the worst it should be able to do is show the
    wrong month.
    """
    default = default or timezone.localdate()
    try:
        year_text, month_text = str(raw).split('-')[:2]
        year, month = int(year_text), int(month_text)
    except (AttributeError, TypeError, ValueError):
        return default.year, default.month

    if not 1 <= month <= 12 or not 1970 <= year <= 2200:
        return default.year, default.month
    return year, month


def own_leave_in_range(user, start, end):
    """
    {date: 'approved'|'pending'} for the employee's own leave in the
    period, in one query.

    Only their own: a colleague's leave belongs to the planning, not to
    the calendar someone picks their own dates in.
    """
    marks = {}
    requests = user.leave_requests.filter(
        status__in=ACTIVE_STATUSES, start_date__lte=end, end_date__gte=start
    ).only('status', 'start_date', 'end_date')

    for leave in requests:
        kind = (
            'approved' if leave.status == LeaveStatus.APPROVED else 'pending'
        )
        day = max(leave.start_date, start)
        last = min(leave.end_date, end)
        while day <= last:
            # An approved leave outranks a pending one on the same day:
            # it is the firmer fact about that date.
            if marks.get(day) != 'approved':
                marks[day] = kind
            day += timedelta(days=1)
    return marks


def month_grid(user, year, month, start=None, end=None, today=None):
    """
    One month as rows of seven cells, Monday first.

    Padding before the 1st and after the last day is None, which the
    template renders as an empty box — a disabled button for a day in
    another month is a tap target that does nothing.

    Costs two queries: the holidays of the month, and the employee's own
    leave in it.
    """
    today = today or timezone.localdate()
    first, last = month_bounds(year, month)

    holidays = balance.holiday_names_in_range(first, last)
    mine = own_leave_in_range(user, first, last) if user else {}

    cells = []
    for day in balance.days_in_range(first, last):
        reason = balance.non_working_reason(day, holidays)
        selected = None
        if start and end and start <= day <= end:
            if day == start:
                selected = 'start'
            elif day == end:
                selected = 'end'
            else:
                selected = 'in'
        elif start and day == start:
            selected = 'start'

        past = day < today
        cells.append(
            {
                'date': day,
                'day': day.day,
                'past': past,
                'off_kind': reason[0] if reason else '',
                'off_label': _off_label(reason),
                'mine': mine.get(day, ''),
                'selected': selected or '',
                'is_today': day == today,
                # A past day cannot be asked for, so it is not a button.
                # Everything else can: a Sunday inside a range is normal
                # and simply is not counted.
                'selectable': not past,
            }
        )

    # Monday=0: that is how many blanks the month starts with.
    rows = []
    row = [None] * first.weekday()
    for cell in cells:
        row.append(cell)
        if len(row) == 7:
            rows.append(row)
            row = []
    if row:
        rows.append(row + [None] * (7 - len(row)))

    previous_year, previous_month = shift_month(year, month, -1)
    next_year, next_month = shift_month(year, month, 1)

    return {
        'year': year,
        'month': month,
        'first_day': first,
        'rows': rows,
        'weekdays': list(zip(WEEKDAY_ABBR, WEEKDAY_NAMES, strict=True)),
        'previous_month': f'{previous_year:04d}-{previous_month:02d}',
        'next_month': f'{next_year:04d}-{next_month:02d}',
        # Nothing before the current month is askable, so there is
        # nothing to go back to.
        'has_previous': (previous_year, previous_month)
        >= (today.year, today.month),
        'holidays': holidays,
    }


def _off_label(reason):
    """
    What the day's aria-label adds about a day that is not counted.

    'Dimanche', or 'jour férié : Fête de la Révolution' — the kind and
    then the name, because "jour férié" alone is what a screen reader
    user needs first.
    """
    if reason is None:
        return ''
    kind, name = reason
    if kind == 'sunday':
        return 'dimanche'
    return f'jour férié : {name}'
