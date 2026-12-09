"""
Every status transition of a leave request, in one place.

A request moves through exactly six transitions:

    submit        —            -> PENDING
    hr_review     PENDING      -> HR_APPROVED | REJECTED_BY_HR
    ceo_decide    HR_APPROVED  -> APPROVED | REJECTED_BY_CEO
    cancel        PENDING |
                  HR_APPROVED  -> CANCELLED

Each one does the same four things, which is why they belong together:
check that the move is still legal, write the new status, write the
audit entry, and notify whoever needs to know. Spread across the views
it was possible — and it happened — for a path to update the status and
forget the audit entry, or to notify about a decision that had been
rolled back.

Two rules hold everywhere here:

  * The database work happens inside `transaction.atomic()` with the row
    locked, and the status is re-read under that lock. Two people
    pressing Approuver at the same moment produce one decision, not two.

  * Notifications are queued inside the same transaction, so a
    transition that rolls back takes its notifications with it and one
    that commits can never lose them. Nothing is handed to an SMTP
    server during the request; see services.notifications.

A refusal is raised as `TransitionRefused`, whose message is French and
meant to be shown to the user as-is.

`submission_problems()` is the one implementation of "may this request be
submitted": the form refuses with it, the request screen shows its
warnings with it, and `submit()` checks it again under the row lock. No
rule about a leave request is written anywhere else.
"""

import logging
from dataclasses import dataclass

from django.db import connection, transaction
from django.utils import timezone

from ..models import (
    AuditAction,
    AuditLog,
    LeaveRequest,
    LeaveStatus,
    User,
    status_presentation,
)
from . import balance, notifications

logger = logging.getLogger(__name__)


class TransitionRefused(Exception):
    """
    The transition cannot be made, with a French explanation.

    Raised for every refusal the user is allowed to see: a double
    booking, an insufficient balance, a request somebody else has
    already decided.
    """


# --------------------------------------------------------------- locking


def lock_rows(queryset):
    """
    Add FOR UPDATE to `queryset` where the database supports it.

    PostgreSQL, which runs in production, takes a real row lock so two
    people cannot decide on the same request at once. SQLite — used by
    the test run, see USE_SQLITE in settings — has no
    SELECT ... FOR UPDATE and would raise NotSupportedError; it
    serialises writes on its own, so skipping the clause there is safe.
    """
    if connection.features.has_select_for_update:
        return queryset.select_for_update()
    return queryset


def locked_request(request_id, expected_status):
    """
    Fetch a leave request with its row locked, or None if somebody else
    has already moved it on.

    Must be called inside transaction.atomic(). Re-reading the status
    under the lock is the whole point: two people opening the same
    request and both pressing Approuver used to produce two decisions on
    one request, the second silently overwriting the first.
    """
    leave_request = lock_rows(
        LeaveRequest.objects.filter(id=request_id)
    ).first()

    if leave_request is None or leave_request.status != expected_status:
        return None
    return leave_request


# ---------------------------------------------------------------- submit


def submit(user, leave_request):
    """
    Save a new request as PENDING.

    Raises TransitionRefused if the dates overlap another of the
    employee's own requests, or if the days asked for exceed what is
    still available in any year the leave touches.

    The employee's row is locked for the duration, so two submissions
    sent at the same moment cannot both pass these checks on the basis
    of the same stale figures.
    """
    with transaction.atomic():
        # Locking the employee's own row is enough: every check below is
        # about that one employee's requests.
        locked_user = lock_rows(User.objects.filter(pk=user.pk)).get()

        # The same checks the form ran and the summary displayed, run
        # again here under the lock. The first one is the refusal: they
        # are ordered so that the most structural problem is reported.
        problems = submission_problems(
            locked_user,
            leave_request.start_date,
            leave_request.end_date,
            exclude_pk=leave_request.pk,
        )
        if problems:
            raise TransitionRefused(problems[0].message)

        leave_request.status = LeaveStatus.PENDING
        leave_request.save()

        AuditLog.objects.create(
            leave_request=leave_request,
            action=AuditAction.SUBMITTED,
            performed_by=user,
            notes=f"Demande soumise: {leave_request.number_of_days} jours",
        )

        notifications.notify_hr_new_request(leave_request)

    return leave_request


# ------------------------------------------------- is this request legal?
#
# One implementation, three callers:
#
#   forms.LeaveRequestForm.clean  refuses the POST before anything is saved
#   views.requests.request_picker shows the warnings while dates are picked
#   submit() above               checks again under the row lock
#
# Written here rather than in the form because the rules are about leave,
# not about an HTML form, and because the screen has to be able to show
# *all* of them at once while a form raises on the first. A rule added
# here appears in the warnings, in the form errors and in the final
# check, in one edit — which is the only way the "Envoyer" button and the
# server can be guaranteed to agree.

#: Problem codes, so a caller can react to a kind of problem without
#: matching on French text.
END_BEFORE_START = 'END_BEFORE_START'
PAST = 'PAST'
NO_WORKING_DAY = 'NO_WORKING_DAY'
OVERLAP = 'OVERLAP'
INSUFFICIENT_BALANCE = 'INSUFFICIENT_BALANCE'


@dataclass(frozen=True)
class Problem:
    """
    One reason a request cannot be submitted.

    `message` is French and is shown as-is, whether as a form error, a
    warning under the calendar or the text of a TransitionRefused.
    """

    code: str
    message: str


def submission_problems(
    user, start_date, end_date, exclude_pk=None, figures=None
):
    """
    Everything wrong with asking `user` for leave from `start_date` to
    `end_date`, worst first. An empty list means the request is legal.

    `exclude_pk` leaves one request out of the overlap check, so a saved
    request is not found clashing with itself.

    Both dates missing is not a problem here: a field that was not filled
    in is the form's own error, and the summary simply has nothing to
    show yet. A `user` of None checks only the rules that do not depend
    on whose leave it is.

    `figures` is an optional {year: balance} from
    `balance.balances_by_year`; the request screen already has them for
    its summary and passes them in rather than paying twice.
    """
    if not start_date or not end_date:
        return []

    problems = []

    if end_date < start_date:
        # Nothing below means anything on a backwards range: the day
        # count is zero and the overlap window is empty.
        problems.append(
            Problem(
                END_BEFORE_START,
                "La date de fin doit être égale ou postérieure à la date "
                "de début",
            )
        )
        return problems

    if start_date < timezone.localdate():
        problems.append(
            Problem(PAST, "La date de début ne peut pas être dans le passé")
        )

    days_per_year = balance.working_days_by_year(start_date, end_date)

    if not sum(days_per_year.values()):
        problems.append(
            Problem(
                NO_WORKING_DAY,
                "Vos dates sélectionnées ne contiennent aucun jour "
                "ouvrable (seulement week-ends/jours fériés). Veuillez "
                "sélectionner des dates qui incluent au moins un jour "
                "ouvrable.",
            )
        )

    if user is None:
        # The dates have been checked; the rules below are about whose
        # leave this is, and there is nobody to ask.
        return problems

    clash = balance.find_overlapping_requests(
        user, start_date, end_date, exclude_pk=exclude_pk
    ).first()
    if clash is not None:
        problems.append(
            Problem(
                OVERLAP,
                "Vous avez déjà une demande sur cette période : "
                f"du {clash.start_date.strftime('%d/%m/%Y')} au "
                f"{clash.end_date.strftime('%d/%m/%Y')} "
                f"({status_presentation(clash.status)['label']}). "
                "Annulez-la ou choisissez d'autres dates.",
            )
        )

    problems.extend(_balance_problems(user, days_per_year, figures))
    return problems


def _balance_problems(user, days_per_year, figures=None):
    """
    One problem per year whose available balance is too small.

    A leave straddling 31 December is charged to two entitlements, so
    each year is checked against its own available balance — and the
    message names the year when there is more than one.
    """
    problems = []
    years = sorted(year for year, days in days_per_year.items() if days)
    if not years:
        return problems

    if figures is None:
        figures = balance.balances_by_year(user, years)

    for year in years:
        needed = days_per_year[year]
        available = figures[year]['available']
        if needed <= available:
            continue

        pending = figures[year]['pending']
        suffix = f" pour {year}" if len(years) > 1 else ""
        message = (
            f"Solde insuffisant{suffix} : vous demandez {needed} "
            f"jour(s) et votre solde disponible est de "
            f"{available} jour(s)"
        )
        if pending:
            message += (
                f", dont {pending} jour(s) déjà en attente de validation"
            )
        problems.append(Problem(INSUFFICIENT_BALANCE, message + "."))

    return problems


# ------------------------------------------------------------- HR review


def hr_review(request_id, reviewer, approve, notes=''):
    """
    PENDING -> HR_APPROVED or REJECTED_BY_HR.

    Raises TransitionRefused if the request is no longer PENDING, which
    means another RH decided it in the meantime.
    """
    notes = notes or ''

    with transaction.atomic():
        leave_request = locked_request(request_id, LeaveStatus.PENDING)
        if leave_request is None:
            raise TransitionRefused(
                "Cette demande vient d'être traitée par quelqu'un d'autre. "
                "Aucune modification n'a été enregistrée."
            )

        leave_request.hr_reviewed_by = reviewer
        leave_request.hr_reviewed_at = timezone.now()
        leave_request.hr_notes = notes

        if approve:
            leave_request.status = LeaveStatus.HR_APPROVED
            action = AuditAction.HR_APPROVED
        else:
            leave_request.status = LeaveStatus.REJECTED_BY_HR
            # Legacy columns, still displayed by the Django admin.
            leave_request.decision_at = timezone.now()
            action = AuditAction.HR_REJECTED

        leave_request.save()

        AuditLog.objects.create(
            leave_request=leave_request,
            action=action,
            performed_by=reviewer,
            notes=notes or "Aucune note fournie",
        )

        if approve:
            notifications.notify_ceo_pending_decision(leave_request)
            notifications.notify_employee(
                leave_request,
                "Votre demande de congé a été approuvée par les RH et "
                "envoyée au CEO pour décision finale.",
            )
        else:
            message = "Votre demande de congé a été rejetée par les RH."
            if notes:
                message += f"\n\nRaison: {notes}"
            notifications.notify_employee(leave_request, message)

    return leave_request


# ----------------------------------------------------------- CEO decision


def ceo_decide(request_id, decider, approve, notes=''):
    """
    HR_APPROVED -> APPROVED or REJECTED_BY_CEO.

    Raises TransitionRefused if the request is no longer awaiting the
    CEO — decided by someone else, or cancelled by the employee while
    the page was open.
    """
    notes = (notes or '').strip()

    with transaction.atomic():
        leave_request = locked_request(request_id, LeaveStatus.HR_APPROVED)
        if leave_request is None:
            raise TransitionRefused(
                "Cette demande vient d'être traitée. Aucune modification "
                "n'a été enregistrée."
            )

        leave_request.ceo_decision_by = decider
        leave_request.ceo_decision_at = timezone.now()
        leave_request.ceo_notes = notes
        # Legacy columns, still displayed by the Django admin.
        leave_request.decision_at = timezone.now()
        leave_request.decision_by = decider

        if approve:
            leave_request.status = LeaveStatus.APPROVED
            action = AuditAction.CEO_APPROVED
            default_note = "Approuvé par le CEO"
        else:
            leave_request.status = LeaveStatus.REJECTED_BY_CEO
            action = AuditAction.CEO_REJECTED
            default_note = "Rejeté par le CEO"

        leave_request.save()

        AuditLog.objects.create(
            leave_request=leave_request,
            action=action,
            performed_by=decider,
            notes=notes or default_note,
        )

        if approve:
            message = (
                "Bonne nouvelle! Votre demande de congé a été approuvée "
                "par le CEO.\n\nProfitez bien de votre congé!"
            )
            if notes:
                message += f"\n\nCommentaire du CEO : {notes}"
        else:
            message = "Votre demande de congé a été rejetée par le CEO."
            if notes:
                message += f"\n\nMotif : {notes}"
            message += (
                "\n\nVeuillez contacter les RH pour plus d'informations."
            )

        notifications.notify_employee(leave_request, message)
        notifications.notify_hr_of_ceo_decision(
            leave_request, approved=approve
        )

    return leave_request


# ---------------------------------------------------------------- cancel


def cancel(request_id, user):
    """
    PENDING or HR_APPROVED -> CANCELLED, by the employee who owns it.

    Raises TransitionRefused if it can no longer be cancelled, which
    includes the race where the CEO approves it while the employee is
    looking at the dashboard.
    """
    with transaction.atomic():
        leave_request = lock_rows(
            LeaveRequest.objects.filter(id=request_id, user=user)
        ).first()

        if leave_request is None or not leave_request.can_be_cancelled():
            raise TransitionRefused("Cette demande ne peut plus être annulée.")

        previous_status = leave_request.status
        notify_reviewer = leave_request.hr_reviewed_by is not None

        leave_request.status = LeaveStatus.CANCELLED
        # Legacy column, still displayed by the Django admin.
        leave_request.decision_at = timezone.now()
        leave_request.save()

        AuditLog.objects.create(
            leave_request=leave_request,
            action=AuditAction.CANCELLED,
            performed_by=user,
            notes="Annulé par l'employé",
        )

        if notify_reviewer or previous_status == LeaveStatus.HR_APPROVED:
            notifications.notify_cancellation(
                leave_request, previous_status=previous_status
            )

    return leave_request
