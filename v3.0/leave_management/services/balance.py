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

    working_days = 0
    current_date = start_date

    while current_date <= end_date:
        # Monday=0 … Sunday=6
        if current_date.weekday() != 6 and current_date not in holidays:
            working_days += 1
        current_date += timedelta(days=1)

    return working_days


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
        working_days_in_year(req, year, holidays=holidays)
        for req in requests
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
    return user.leave_adjustments.filter(year=year).aggregate(
        total=Sum('days')
    )['total'] or 0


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
    return (
        remaining_days_in_year(user, year)
        - pending_days_in_year(user, year)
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
        ).only(
            'user_id', 'status', 'start_date', 'end_date', 'number_of_days'
        )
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
