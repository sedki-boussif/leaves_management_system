"""
Leave balance arithmetic.

One employee's year looks like this:

    entitlement + adjustments - used          = remaining
    remaining                 - pending       = available

`used` counts approved leave; `pending` counts requests still awaiting
an RH or CEO decision, which are not approved but must not be spendable
twice. `available` is therefore what may still be requested.

Everything is per calendar year because the entitlement is annual, and a
leave straddling 31 December belongs to two of them.

This module is imported by models.User's properties from inside the
method bodies rather than at module level: the service needs the models
and the models want the service, so one of the two imports has to be
deferred. The service is the one that imports normally.
"""

from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Sum
from django.utils import timezone

from ..models import (
    ACTIVE_STATUSES,
    PENDING_STATUSES,
    Holiday,
    LeaveAdjustment,
    LeaveRequest,
    LeaveStatus,
)

# ---------------------------------------------------------------- holidays


def holidays_in_range(start_date, end_date):
    """
    The public holiday dates between two dates, as a set.

    Pulled out so a caller computing many requests can load the whole
    period once instead of querying per request — see
    `total_working_days_in_year`, which does exactly that.
    """
    if end_date < start_date:
        return set()

    return set(
        Holiday.objects.filter(
            date__gte=start_date, date__lte=end_date
        ).values_list('date', flat=True)
    )


def holiday_names_in_range(start_date, end_date):
    """
    The same holidays as `holidays_in_range`, but {date: description}.

    A calendar has to say *which* holiday a day is — the dot's label
    reads "mardi 17 décembre 2026, Fête de la Révolution" — and the
    summary names it in "Non comptés". Everything that only has to know
    whether a day counts keeps using the cheaper set; a dict works
    wherever a set does in the functions below, because they only ever
    test membership.
    """
    if end_date < start_date:
        return {}

    return dict(
        Holiday.objects.filter(
            date__gte=start_date, date__lte=end_date
        ).values_list('date', 'description')
    )


# -------------------------------------------------- what is a working day

#: Monday=0 … Sunday=6. The company works Monday to Saturday, so Sunday
#: is the weekly rest day. Written once, here: every calendar, summary and
#: day count asks the functions below rather than testing a weekday, which
#: is what stops a template from quietly disagreeing with the arithmetic.
WEEKLY_REST_DAY = 6


def is_rest_day(day):
    """True on the weekly rest day, holidays aside."""
    return day.weekday() == WEEKLY_REST_DAY


def is_working_day(day, holidays=()):
    """
    True when `day` is charged to a leave balance.

    `holidays` is a set of dates or a {date: description} mapping; only
    membership is used.
    """
    return not is_rest_day(day) and day not in holidays


def non_working_reason(day, holidays=()):
    """
    Why `day` is not counted, or None when it is.

    Returns (kind, label) with kind 'sunday' or 'holiday'. The label is
    what the interface prints: 'Dimanche', or the holiday's own
    description when one is known.
    """
    if is_rest_day(day):
        return ('sunday', 'Dimanche')
    if day in holidays:
        name = holidays.get(day) if isinstance(holidays, dict) else None
        return ('holiday', name or 'Jour férié')
    return None


def days_in_range(start_date, end_date):
    """Every date from `start_date` to `end_date`, inclusive."""
    day = start_date
    while day <= end_date:
        yield day
        day += timedelta(days=1)


def excluded_days(start_date, end_date, holidays=None):
    """
    The days inside the range that are not counted, with their reason.

    Returns [(date, kind, label)] in date order — what the summary turns
    into "Non comptés : dim. 20, 17 déc. (Fête de la Révolution)".
    """
    if end_date < start_date:
        return []

    if holidays is None:
        holidays = holiday_names_in_range(start_date, end_date)

    found = []
    for day in days_in_range(start_date, end_date):
        reason = non_working_reason(day, holidays)
        if reason is not None:
            found.append((day, reason[0], reason[1]))
    return found


# ------------------------------------------------------------ working days


def calculate_leave_days(start_date, end_date, holidays=None):
    """
    Working days between two dates, inclusive.

    The company works Monday to Saturday: only Sundays are off, plus the
    public holidays recorded in the application.

    `holidays` is an optional pre-loaded set of dates. Passing it avoids
    one query per call, which matters when a report walks hundreds of
    requests; leaving it out loads just the range needed.
    """
    if end_date < start_date:
        return 0

    if holidays is None:
        holidays = holidays_in_range(start_date, end_date)

    return sum(
        1
        for day in days_in_range(start_date, end_date)
        if is_working_day(day, holidays)
    )


def working_days_in_year(leave_request, year, holidays=None):
    """
    Working days of `leave_request` that fall inside the calendar `year`.

    Clipping the request to the year's boundaries is what makes a leave
    straddling 31 December count against each year's entitlement for the
    days actually taken in it.

    A request that lies inside a single year keeps the `number_of_days`
    recorded when it was submitted. Recomputing it would silently restate
    past totals whenever the holiday table changes — adding a public
    holiday for next year would give everyone a day back on leave already
    taken and approved years ago. Only a request that really spans two
    years has to be recounted, because no stored figure says how it
    splits.
    """
    start = max(leave_request.start_date, date(year, 1, 1))
    end = min(leave_request.end_date, date(year, 12, 31))

    if end < start:
        return 0

    if not leave_request.spans_two_years() and leave_request.number_of_days:
        return leave_request.number_of_days

    return calculate_leave_days(start, end, holidays=holidays)


def working_days_by_year(start_date, end_date, holidays=None):
    """
    How many working days the range places in each calendar year.

    {2026: 4, 2027: 3} for a leave across 31 December, {2026: 7} for an
    ordinary one. This is the prospective counterpart of
    `working_days_in_year`: that one answers for a *saved* request and
    deliberately trusts its stored `number_of_days`, while this one
    answers for dates somebody is still choosing, where no stored figure
    exists.
    """
    if end_date < start_date:
        return {}

    if holidays is None:
        holidays = holidays_in_range(start_date, end_date)

    per_year = defaultdict(int)
    for year in range(start_date.year, end_date.year + 1):
        per_year[year] = 0
    for day in days_in_range(start_date, end_date):
        if is_working_day(day, holidays):
            per_year[day.year] += 1
    return dict(per_year)


def requests_overlapping_year(queryset, year):
    """
    Narrow `queryset` to the requests touching `year` at all.

    Filtering on `start_date__year` misses a request that began in
    December and runs into January.
    """
    return queryset.filter(
        start_date__lte=date(year, 12, 31),
        end_date__gte=date(year, 1, 1),
    )


def total_working_days_in_year(requests, year, holidays=None):
    """
    Sum of the working days those requests place inside `year`.

    Only a request spanning two years needs the holiday table, so the
    holidays are loaded once, and only if at least one such request is
    present. A list of ordinary single-year requests costs no query here.
    """
    requests = list(requests)

    if holidays is None and any(req.spans_two_years() for req in requests):
        holidays = holidays_in_range(date(year, 1, 1), date(year, 12, 31))

    return sum(
        working_days_in_year(req, year, holidays=holidays) for req in requests
    )


# -------------------------------------------------------- one employee


def used_days_in_year(user, year):
    """Approved leave days charged to `year`."""
    return total_working_days_in_year(
        requests_overlapping_year(
            user.leave_requests.filter(status=LeaveStatus.APPROVED), year
        ),
        year,
    )


def pending_days_in_year(user, year):
    """
    Days committed to requests awaiting a decision.

    PENDING and HR_APPROVED requests are not approved yet, but the
    employee cannot spend those days twice: an approval that would push
    the balance negative has to be a deliberate decision, not a surprise.
    """
    return total_working_days_in_year(
        requests_overlapping_year(
            user.leave_requests.filter(status__in=PENDING_STATUSES), year
        ),
        year,
    )


def balance_adjustment_in_year(user, year):
    """Sum of the HR balance corrections for `year` (may be negative)."""
    return (
        user.leave_adjustments.filter(year=year).aggregate(total=Sum('days'))[
            'total'
        ]
        or 0
    )


def remaining_days_in_year(user, year):
    """Entitlement plus adjustments, less the approved leave of `year`."""
    return (
        user.leave_entitlement
        + balance_adjustment_in_year(user, year)
        - used_days_in_year(user, year)
    )


def available_days_in_year(user, year):
    """
    What the employee may still ask for in `year`.

    The remaining balance alone over-states it: days already tied up in
    requests awaiting a decision would otherwise be requested twice.
    """
    return remaining_days_in_year(user, year) - pending_days_in_year(
        user, year
    )


def balance_summary(user, year=None):
    """
    Every figure a balance panel shows, for one employee.

    `available` is the one to act on: the remaining balance less whatever
    is already waiting for a decision.
    """
    year = year or timezone.localdate().year

    used = used_days_in_year(user, year)
    adjustment = balance_adjustment_in_year(user, year)
    pending = pending_days_in_year(user, year)
    remaining = user.leave_entitlement + adjustment - used

    return {
        'year': year,
        'entitlement': user.leave_entitlement,
        'adjustment': adjustment,
        'used': used,
        'remaining': remaining,
        'pending': pending,
        'available': remaining - pending,
    }


def balances_by_year(user, years):
    """
    One employee's figures for several years at once, in two queries.

    The per-year functions above each cost three or four queries, and a
    request screen asks for the same year two or three times over — the
    summary, the warnings, the balance line. A leave across 31 December
    asks for two years. Grouping them here is what keeps a tap on a day
    at a flat handful of queries instead of a dozen.

    Returns {year: {'used', 'pending', 'adjustment', 'remaining',
    'available'}}, the same keys `balance_summary` uses for one year.
    """
    years = sorted(set(years))
    if not years:
        return {}

    january = date(years[0], 1, 1)
    december = date(years[-1], 12, 31)

    requests = list(
        user.leave_requests.filter(
            status__in=ACTIVE_STATUSES,
            start_date__lte=december,
            end_date__gte=january,
        ).only('status', 'start_date', 'end_date', 'number_of_days')
    )

    holidays = None
    if any(req.spans_two_years() for req in requests):
        holidays = holidays_in_range(january, december)

    used = defaultdict(int)
    pending = defaultdict(int)
    for req in requests:
        for year in years:
            days = working_days_in_year(req, year, holidays=holidays)
            if not days:
                continue
            if req.status == LeaveStatus.APPROVED:
                used[year] += days
            else:
                pending[year] += days

    adjustments = dict(
        user.leave_adjustments.filter(year__in=years)
        .values_list('year')
        .annotate(total=Sum('days'))
    )

    figures = {}
    for year in years:
        adjustment = adjustments.get(year, 0) or 0
        remaining = user.leave_entitlement + adjustment - used[year]
        figures[year] = {
            'year': year,
            'entitlement': user.leave_entitlement,
            'adjustment': adjustment,
            'used': used[year],
            'remaining': remaining,
            'pending': pending[year],
            'available': remaining - pending[year],
        }
    return figures


def prospective_summary(user, start_date, end_date, figures=None):
    """
    What leave over these dates would cost — the figures the request
    screen's summary shows.

    Returns None when there is nothing to summarise yet (a date missing,
    or an end before its start): the screen then shows the balance alone
    rather than a summary of nonsense.

    A leave straddling 31 December is charged to two entitlements, so the
    days and the balance are reported *per year*; `years` holds one entry
    per calendar year touched, in order. A request inside one year has a
    single entry, which is the ordinary case and reads as one line.

    `figures` is an optional {year: balance} from `balances_by_year`, so
    a caller that already has them — the request screen, which needs the
    same years for its warnings — does not pay for them twice.
    """
    if not start_date or not end_date or end_date < start_date:
        return None

    holidays = holiday_names_in_range(start_date, end_date)
    per_year = working_days_by_year(start_date, end_date, holidays)

    if figures is None and user is not None:
        figures = balances_by_year(user, per_year)

    years = []
    for year in sorted(per_year):
        days = per_year[year]
        available = figures[year]['available'] if figures else 0
        years.append(
            {
                'year': year,
                'days': days,
                'available': available,
                'after': available - days,
            }
        )

    return {
        'days': sum(per_year.values()),
        'excluded': excluded_days(start_date, end_date, holidays),
        'years': years,
        'spans_two_years': len(years) > 1,
        # The headline figures, which for a single-year request are the
        # only ones shown.
        'available': years[0]['available'] if years else 0,
        'after': years[0]['after'] if years else 0,
        'negative': any(entry['after'] < 0 for entry in years),
    }


# ------------------------------------------------------- many employees


def balances_for(users, year=None):
    """
    `balance_summary` for a whole list of employees, in three queries
    whatever the list's length.

    The per-employee version costs four queries each, which is how the HR
    dashboard reached 193 queries for 30 employees and manage_users 290.
    Here the requests and the adjustments are each fetched once, grouped
    in Python, and the holiday table is read only if some request spans
    two years.

    Returns {user_id: summary dict}.
    """
    year = year or timezone.localdate().year
    users = list(users)
    if not users:
        return {}

    user_ids = [user.pk for user in users]
    january = date(year, 1, 1)
    december = date(year, 12, 31)

    # 1. every request of these employees that touches the year
    requests = list(
        LeaveRequest.objects.filter(
            user_id__in=user_ids,
            status__in=ACTIVE_STATUSES,
            start_date__lte=december,
            end_date__gte=january,
        ).only('user_id', 'status', 'start_date', 'end_date', 'number_of_days')
    )

    # 2. the holidays, once, and only if a request actually needs them
    holidays = None
    if any(req.spans_two_years() for req in requests):
        holidays = holidays_in_range(january, december)

    used = defaultdict(int)
    pending = defaultdict(int)
    for req in requests:
        days = working_days_in_year(req, year, holidays=holidays)
        if req.status == LeaveStatus.APPROVED:
            used[req.user_id] += days
        else:
            pending[req.user_id] += days

    # 3. the adjustments, grouped by the database
    adjustments = dict(
        LeaveAdjustment.objects.filter(user_id__in=user_ids, year=year)
        .values_list('user_id')
        .annotate(total=Sum('days'))
    )

    summaries = {}
    for user in users:
        adjustment = adjustments.get(user.pk, 0) or 0
        used_days = used[user.pk]
        remaining = user.leave_entitlement + adjustment - used_days
        pending_days = pending[user.pk]
        summaries[user.pk] = {
            'year': year,
            'entitlement': user.leave_entitlement,
            'adjustment': adjustment,
            'used': used_days,
            'remaining': remaining,
            'pending': pending_days,
            'available': remaining - pending_days,
        }
    return summaries


# ------------------------------------------------------------- overlaps


def find_overlapping_requests(user, start_date, end_date, exclude_pk=None):
    """
    The employee's own requests whose dates overlap [start_date, end_date].

    Two requests covering the same day are always a mistake — a double
    booking charged twice to the balance — so a new one is refused rather
    than left for the RH to notice.
    """
    overlapping = LeaveRequest.objects.filter(
        user=user,
        status__in=ACTIVE_STATUSES,
        start_date__lte=end_date,
        end_date__gte=start_date,
    )
    if exclude_pk is not None:
        overlapping = overlapping.exclude(pk=exclude_pk)
    return overlapping.order_by('start_date')
