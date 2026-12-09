"""
Who is away, and when.

One service behind two renderings of the same fortnight: a grid of one
row per person on a computer, and a list grouped by day on a phone,
where fourteen columns do not fit at 375 px. Both come from this
function, so they cannot say different things.

**Privacy.** The brief allows employees to see the team planning with
"names and dates only, never the reason". That is enforced here rather
than in the template: an employee is told about their colleagues'
*approved* leave and nothing else — not a reason, not a request still
waiting for a decision, which is nobody's business until it is granted.
Their own pending requests do appear, striped, because they are theirs.
The RH and the Directeur Général see approved and pending for everyone,
which is the job.

A template cannot leak what it was never given: `cells` carry a state
and a name, and no LeaveRequest ever reaches the page.

**Cost.** Three queries whatever the size of the team — the people, the
leave of the period, the holidays — because a row per employee is how a
planning becomes slow the moment the company grows.
"""

from collections import defaultdict
from datetime import timedelta

from django.utils import timezone

from ..models import PENDING_STATUSES, LeaveRequest, LeaveStatus, Role
from . import balance, people

#: A fortnight at a time, like the planning in the RH mockup: long
#: enough to plan around, short enough to read at a glance.
PERIOD_DAYS = 14

#: The filter's "no filter" value, in the URL as ?service=tous.
ALL_SERVICES = 'tous'


def can_see_pending(user):
    """
    Whether `user` may see requests that are still awaiting a decision.

    The RH and the Directeur Général decide on them, so they see them.
    An employee sees only their own.
    """
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or user.role in (Role.HR, Role.CEO))
    )


def period_start(reference=None, today=None):
    """
    The first day of the fortnight shown.

    Defaults to today, so the planning opens on "now" rather than on a
    week already half gone.
    """
    return reference or today or timezone.localdate()


def shift_period(start, offset):
    """The same fortnight, `offset` fortnights earlier or later."""
    return start + timedelta(days=PERIOD_DAYS * offset)


def planning(viewer, start, department=None, today=None):
    """
    The fortnight from `start`, for `viewer`.

    `department` narrows the people to one service; None is the whole
    team. Returns the day headers, one row per person, and the same
    thing grouped by day for the phone.
    """
    today = today or timezone.localdate()
    end = start + timedelta(days=PERIOD_DAYS - 1)

    # 1. the people
    staff = people.staff_by_name().select_related('department')
    if department is not None:
        staff = staff.filter(department=department)
    staff = list(staff)
    by_id = {person.pk: person for person in staff}

    # 2. their leave over the period, in one query.
    #
    # values_list, not model instances: the planning never needs a
    # LeaveRequest, and a template handed one can print its reason. What
    # leaves this query is a user id, a status and two dates.
    leaves = LeaveRequest.objects.filter(
        user_id__in=by_id,
        status__in=[LeaveStatus.APPROVED, *PENDING_STATUSES],
        start_date__lte=end,
        end_date__gte=start,
    ).values_list('user_id', 'status', 'start_date', 'end_date')

    # 3. the holidays of the period
    holidays = balance.holiday_names_in_range(start, end)

    days = [
        {
            'date': day,
            'is_off': not balance.is_working_day(day, holidays),
            'holiday': holidays.get(day, ''),
            'is_today': day == today,
        }
        for day in balance.days_in_range(start, end)
    ]

    states = defaultdict(dict)
    for user_id, status, leave_start, leave_end in leaves:
        state = 'approved' if status == LeaveStatus.APPROVED else 'pending'
        if not _may_see(viewer, user_id, state):
            continue
        day = max(leave_start, start)
        last = min(leave_end, end)
        while day <= last:
            # Approved outranks pending on the same day: it is the
            # firmer fact, and one of the two is being cancelled anyway.
            if states[user_id].get(day) != 'approved':
                states[user_id][day] = state
            day += timedelta(days=1)

    rows = []
    for person in staff:
        own = states.get(person.pk, {})
        rows.append(
            {
                'id': person.pk,
                'name': person.get_full_name() or person.username,
                'department': person.department.name
                if person.department
                else '',
                'is_viewer': viewer is not None and person.pk == viewer.pk,
                'cells': [
                    {
                        'date': day['date'],
                        'state': own.get(day['date'], ''),
                        'is_off': day['is_off'],
                        'is_today': day['is_today'],
                    }
                    for day in days
                ],
                'days_away': len(own),
            }
        )

    # The phone's view of exactly the same thing: only the days when
    # somebody is away, each naming who.
    by_day = []
    for index, day in enumerate(days):
        away = [
            {
                'name': row['name'],
                'department': row['department'],
                'state': row['cells'][index]['state'],
                'is_viewer': row['is_viewer'],
            }
            for row in rows
            if row['cells'][index]['state']
        ]
        if away:
            by_day.append({**day, 'people': away})

    return {
        'start': start,
        'end': end,
        'days': days,
        'rows': rows,
        'by_day': by_day,
        'previous_start': shift_period(start, -1),
        'next_start': shift_period(start, 1),
        'anybody_away': any(row['days_away'] for row in rows),
        'shows_pending': can_see_pending(viewer),
    }


def _may_see(viewer, user_id, state):
    """
    Whether `viewer` is allowed to know about this day of leave.

    Approved leave is the team planning and everyone sees it. A request
    still waiting for a decision is only visible to the person who made
    it and to whoever has to decide on it.
    """
    if state == 'approved':
        return True
    if viewer is not None and user_id == viewer.pk:
        return True
    return can_see_pending(viewer)
