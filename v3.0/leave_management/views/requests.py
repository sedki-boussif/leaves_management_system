"""The employee's own requests: the list, submitting, cancelling."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Max, Min
from django.http import QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from ..forms import LeaveRequestForm
from ..models import LeaveRequest, LeaveStatus, status_presentation
from ..services import workflow
from ..services.balance import (
    balance_summary,
    calculate_leave_days,
    requests_overlapping_year,
)


@login_required
def submit_leave_request(request):
    """Employee submits a new leave request"""
    if request.method == 'POST':
        form = LeaveRequestForm(request.POST, user=request.user)

        if form.is_valid():
            leave_request = form.save(commit=False)
            leave_request.user = request.user
            leave_request.number_of_days = calculate_leave_days(
                leave_request.start_date, leave_request.end_date
            )

            try:
                workflow.submit(request.user, leave_request)
            except workflow.TransitionRefused as refusal:
                messages.error(request, str(refusal))
            else:
                messages.success(
                    request,
                    "Demande de congé soumise avec succès! "
                    "Elle sera examinée par les RH.",
                )
                return redirect('dashboard')
    else:
        form = LeaveRequestForm(user=request.user)

    return render(
        request,
        'leave_management/submit_request.html',
        {
            'form': form,
            'balance': balance_summary(request.user),
        },
    )


@login_required
@require_POST
def cancel_leave_request(request, request_id):
    """Employee cancels their own pending/HR-approved request"""
    # get_object_or_404 first, so an id belonging to somebody else is a
    # 404 rather than a refusal message.
    get_object_or_404(LeaveRequest, id=request_id, user=request.user)

    try:
        workflow.cancel(request_id, request.user)
    except workflow.TransitionRefused as refusal:
        messages.error(request, str(refusal))
    else:
        messages.success(request, "Demande de congé annulée.")

    return redirect(_safe_next(request) or 'dashboard')


def _safe_next(request):
    """
    Where to go after cancelling: back to the page it was asked from.

    Only a path on this site is accepted, never an absolute URL — a
    `next` an attacker can set is an open redirect, and this one arrives
    in a POST body.
    """
    target = request.POST.get('next')
    if target and url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return target
    return None


# --------------------------------------------------------- mes demandes

#: One page of requests. Twenty cards is about three screens on a phone,
#: which is as far as anyone scrolls before reaching for the filters.
PAGE_SIZE = 20

#: The filter's "no filter" value, in the URL as ?statut=tous.
ALL = 'tous'


def _filter_choices(user):
    """
    The years and statuses the two filters offer.

    The years come from one aggregate — the first and last date this
    employee has ever asked for — rather than from the rows, so the cost
    does not grow with the number of requests. The current year is always
    offered, including to somebody who has never asked for leave.
    """
    span = user.leave_requests.aggregate(
        first=Min('start_date'), last=Max('end_date')
    )
    this_year = timezone.localdate().year

    years = {this_year}
    if span['first']:
        years.update(range(span['first'].year, span['last'].year + 1))

    return {
        'years': sorted(years, reverse=True),
        'statuses': [
            (value, status_presentation(value)['label'])
            for value, _ in LeaveStatus.choices
        ],
    }


def _requested_year(raw, years):
    """
    The year asked for in the URL, or None for "every year".

    An unparsable or unknown year is treated as no filter rather than as
    an error: a hand-edited URL should show the list, not a 500.
    """
    if not raw or raw == ALL:
        return None
    try:
        year = int(raw)
    except (TypeError, ValueError):
        return None
    return year if year in years else None


def _my_requests_context(request):
    """
    The filtered, paginated list — shared by the page and the fragment.

    Both entry points build exactly the same context, which is what makes
    the HTMX swap and a plain reload show the same thing.
    """
    choices = _filter_choices(request.user)

    year = _requested_year(request.GET.get('annee'), choices['years'])
    status = request.GET.get('statut') or ALL
    if status not in dict(LeaveStatus.choices):
        status = ALL

    # select_related: every card can name the RH who reviewed it and the
    # DG who decided it, which is three joins instead of three queries
    # per card.
    requests = request.user.leave_requests.select_related(
        'hr_reviewed_by', 'ceo_decision_by'
    ).order_by('-submitted_at', '-pk')

    if year is not None:
        requests = requests_overlapping_year(requests, year)
    if status != ALL:
        requests = requests.filter(status=status)

    paginator = Paginator(requests, PAGE_SIZE)
    page = paginator.get_page(request.GET.get('page'))

    # The filters have to survive a page link, and the page number must
    # not survive a filter change.
    kept = QueryDict(mutable=True)
    if year is not None:
        kept['annee'] = year
    if status != ALL:
        kept['statut'] = status
    query = kept.urlencode()

    return {
        'page': page,
        'total': paginator.count,
        'years': choices['years'],
        'statuses': choices['statuses'],
        'selected_year': year,
        'selected_status': status,
        'filtered': year is not None or status != ALL,
        'filter_query': f'&{query}' if query else '',
        'cancel_next': reverse('my_requests'),
    }


@login_required
def my_requests(request):
    """
    Every request this person has made, newest first.

    Its own screen rather than a panel on the home page: an employee
    looking for "what happened to my December leave" should not have to
    read past their balance to find it (brief, 4a review decision 3).
    """
    return render(
        request,
        'leave_management/my_requests.html',
        _my_requests_context(request),
    )


@login_required
def my_requests_list(request):
    """
    The list alone, for HTMX.

    The filters and the pagination links target this; without JavaScript
    the same parameters go to `my_requests` above and the whole page is
    rendered. Neither path knows anything the other does not.
    """
    return render(
        request,
        'leave_management/_my_requests_list.html',
        _my_requests_context(request),
    )
