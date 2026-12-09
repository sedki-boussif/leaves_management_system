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
"""

import logging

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

        _refuse_if_overlapping(locked_user, leave_request)
        _refuse_if_over_balance(locked_user, leave_request)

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


def _refuse_if_overlapping(user, leave_request):
    clash = balance.find_overlapping_requests(
        user, leave_request.start_date, leave_request.end_date
    ).first()

    if clash is None:
        return

    raise TransitionRefused(
        "Vous avez déjà une demande sur cette période : "
        f"du {clash.start_date.strftime('%d/%m/%Y')} au "
        f"{clash.end_date.strftime('%d/%m/%Y')} "
        f"({status_presentation(clash.status)['label']}). "
        "Annulez-la ou choisissez d'autres dates."
    )


def _refuse_if_over_balance(user, leave_request):
    # A leave straddling 31 December is charged to two entitlements, so
    # each year is checked against its own available balance.
    years = sorted(
        {leave_request.start_date.year, leave_request.end_date.year}
    )

    for year in years:
        needed = balance.working_days_in_year(leave_request, year)
        if not needed:
            continue

        available = balance.available_days_in_year(user, year)
        if needed <= available:
            continue

        pending = balance.pending_days_in_year(user, year)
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
        raise TransitionRefused(message + ".")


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
