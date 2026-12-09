"""The employee's own requests: the list, submitting, cancelling."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Max, Min
from django.http import QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from ..forms import LeaveRequestForm
from ..models import LeaveRequest, LeaveStatus, status_presentation
from ..services import workflow
from ..services.balance import (
    balance_summary,
    balances_by_year,
    calculate_leave_days,
    prospective_summary,
    requests_overlapping_year,
)
from ..services.calendars import month_grid, parse_month


@login_required
def submit_leave_request(request):
    """
    Nouvelle demande: pick the first day, then the last.

    One form, posted to itself. Picking a day, changing month or asking
    for an updated summary posts the form too, and must not save
    anything, so those controls name themselves — `pick`, `month`,
    `apercu` — and a POST carrying any of them only re-renders.
    Everything else is the employee pressing "Envoyer".

    The test for a preview is on the *presence* of those names rather
    than on the absence of `envoyer`, so the direction of any doubt is
    "do not write": an unrecognised POST is a submission the server then
    validates in full, and a stray `pick` can only ever re-render.

    **Nothing travels in the URL.** The calendar could have navigated by
    GET, which would make the month bookmarkable, but the form also
    carries the motif, and a motif can be private: in a query string it
    would be written to the browser's history and to the web server's
    access log. A POST body is in neither.

    With HTMX those controls swap the picker alone (see
    `request_picker`); without it they submit the form and this view
    re-renders the whole page, motif included, because the motif came
    with the POST.
    """
    submitting = request.method == 'POST' and not (
        PREVIEW_FIELDS & set(request.POST)
    )

    if submitting:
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
                # The screen had disabled "Envoyer" for this, so getting
                # here means the facts changed under the employee's feet
                # — or that the button was never disabled because the
                # page has no JavaScript and the dates were typed.
                messages.error(request, str(refusal))
            else:
                messages.success(
                    request,
                    "Demande de congé soumise avec succès! "
                    "Elle sera examinée par les RH.",
                )
                # POST/redirect/GET: the confirmation screen is a page of
                # its own, so a reload cannot resubmit anything.
                return redirect(
                    'request_submitted', request_id=leave_request.pk
                )
    else:
        form = LeaveRequestForm(user=request.user)

    context = _picker_context(request)
    context['form'] = form
    if submitting:
        # The form's errors are the same submission problems the summary
        # already lists; showing them again under the button would say
        # everything twice.
        context['form_errors'] = form.errors.get('__all__', [])

    return render(request, 'leave_management/submit_request.html', context)


@login_required
def request_picker(request):
    """
    The calendar and the summary alone, for HTMX.

    Answers the same POST the page answers, and renders the fragment the
    page includes, so the swapped version and a full reload cannot
    disagree — one context builder and one template serve both.
    """
    return render(
        request,
        'leave_management/_request_picker.html',
        _picker_context(request),
    )


def _picked_dates(data, today):
    """
    The selection after this request: (start, end).

    The calendar is two taps — the first day, then the last — and the
    server decides what a tap means, so no JavaScript has to re-implement
    it and the no-JavaScript path behaves identically:

      * nothing chosen yet, or a complete range already chosen → start
        over at the day tapped;
      * a single day chosen and the tap is on or after it → that is the
        last day;
      * a tap before the first day → start over there, because the
        alternative is refusing the tap and leaving the employee stuck.

    With no `pick` the two date fields are the selection, which is what
    the page falls back to without JavaScript and what someone typing
    dates uses.
    """
    start = _as_date(data.get('start_date'))
    end = _as_date(data.get('end_date'))
    picked = _as_date(data.get('pick'))

    if picked is None:
        return start, end

    if picked < today:
        # A past day is not a button; this can only be a stale or
        # hand-made request.
        return start, end

    if start is None:
        return picked, picked
    if picked < start:
        return picked, picked
    if end is None or end == start:
        # The second tap closes the range.
        return start, picked
    # A complete range was already chosen: this tap starts a new one.
    return picked, picked


def _as_date(raw):
    """
    An ISO date from the form, or None — never an exception.

    parse_date() returns None for something that is not a date at all,
    but *raises* ValueError for a well-formed impossible one like
    2026-13-45, which a hand-edited form or a confused browser can
    certainly send.
    """
    if not raw:
        return None
    try:
        return parse_date(str(raw).strip())
    except ValueError:
        return None


def _picker_context(request):
    """
    Everything the calendar and the summary need.

    Shared by the page and the HTMX fragment. Reads POST when there is
    one and GET otherwise, so the first visit — a plain GET — lands on
    the current month with nothing selected.
    """
    data = request.POST if request.method == 'POST' else request.GET
    user = request.user
    today = timezone.localdate()

    start, end = _picked_dates(data, today)

    # Which month to show: the one asked for, else the month of the
    # chosen start, else this month. Picking a day in December and
    # getting January back would be its own bug.
    default = start or today
    if data.get('month'):
        year, month = parse_month(data.get('month'), default=default)
    else:
        year, month = default.year, default.month

    # The whole point of the screen: what these dates would cost, and
    # every reason they would be refused — from the one function the
    # form and submit() use, so the button and the server agree.
    #
    # The balance of every year the request touches is read once and
    # handed to both: a tap on a day otherwise asked for the same year's
    # figures three times over.
    figures = None
    if start and end and start <= end:
        figures = balances_by_year(user, range(start.year, end.year + 1))
    summary = prospective_summary(user, start, end, figures=figures)
    problems = workflow.submission_problems(user, start, end, figures=figures)

    return {
        'calendar': month_grid(
            user, year, month, start=start, end=end, today=today
        ),
        'start_date': start,
        'end_date': end,
        'summary': summary,
        'problems': problems,
        # "Envoyer" is enabled only when there is a range and nothing
        # wrong with it. The server checks again anyway.
        'can_send': bool(summary) and not problems,
        # Only ever from a POST body. A motif can be private, nothing on
        # this screen sends it by GET, and echoing one out of a query
        # string back into the field would put it there — and then into
        # the history of every page that follows.
        'reason': request.POST.get('reason', ''),
        'balance': balance_summary(user),
        'today': today,
    }


@login_required
def request_submitted(request, request_id):
    """
    "Demande envoyée": the confirmation screen.

    Its own page, reached by a redirect, so a reload shows the
    confirmation instead of submitting anything again. Somebody else's
    request is a 404, not a refusal: the id is not theirs to know about.
    """
    leave_request = get_object_or_404(
        LeaveRequest, id=request_id, user=request.user
    )

    return render(
        request,
        'leave_management/request_submitted.html',
        {'leave': leave_request},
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


#: Posting any of these means "show me the summary again", never "save".
#: `pick` is a day button, `month` an arrow, `apercu` the button beside
#: the two date fields.
PREVIEW_FIELDS = frozenset({'pick', 'month', 'apercu'})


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
