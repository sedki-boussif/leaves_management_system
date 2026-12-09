"""
« Planning d'équipe »: who is away over the next fortnight.

One page for every role. What differs is what the service hands back —
an employee is given their colleagues' approved leave and nothing more —
so this module only reads the filters and renders.

Built in 4b for the employees. The RH and the DG reach the same URL and
already see what they are entitled to; their menu entries arrive with
the rest of their redesign in 4c and 4d.
"""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone
from django.utils.dateparse import parse_date

from ..models import Department
from ..services import planning as planning_service


def _requested_start(raw, today):
    """
    The fortnight asked for in the URL, or the one starting today.

    A nonsense value shows the current period rather than raising: it is
    a query parameter, and the worst it should do is show the wrong
    fortnight.
    """
    if not raw:
        return today
    try:
        parsed = parse_date(str(raw).strip())
    except ValueError:
        return today
    return parsed or today


def _requested_department(raw, user):
    """
    (department, selected) — which service to show.

    The default is the viewer's own: "who is away in my team" is the
    question people open this page with. "Toute l'équipe" is one choice
    away, and is the default for somebody with no service on file.
    """
    if raw == planning_service.ALL_SERVICES:
        return None, planning_service.ALL_SERVICES

    if raw:
        try:
            return (
                Department.objects.filter(pk=int(raw)).first(),
                str(int(raw)),
            )
        except (TypeError, ValueError):
            return None, planning_service.ALL_SERVICES

    own = user.department
    if own is not None:
        return own, str(own.pk)
    return None, planning_service.ALL_SERVICES


@login_required
def team_planning(request):
    """The fortnight, as a grid on a computer and a list on a phone."""
    today = timezone.localdate()
    start = _requested_start(request.GET.get('debut'), today)
    department, selected = _requested_department(
        request.GET.get('service'), request.user
    )

    data = planning_service.planning(
        request.user, start, department=department, today=today
    )

    context = {
        'planning': data,
        'departments': Department.objects.all(),
        'selected_service': selected,
        'all_services': planning_service.ALL_SERVICES,
        'today': today,
    }

    if request.headers.get('HX-Request'):
        return render(
            request, 'leave_management/_planning_period.html', context
        )
    return render(request, 'leave_management/team_planning.html', context)
