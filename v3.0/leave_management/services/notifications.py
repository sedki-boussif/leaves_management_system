"""
Notification e-mail: who gets told what, and in what words.

The wording lives in `templates/emails/*.txt`, not here. Each template's
first non-empty line is the subject and the rest is the body — see
`render_email` — so a change of wording is a template edit and never
touches Python.

**Nothing here talks to an SMTP server.** Each notification is written
to the EmailOutbox table and a systemd timer sends it a minute later
(`manage.py send_queued_emails`). Two consequences, both of them the
point:

  * An approval is never delayed, and never fails, because a mail server
    is slow or down. The web request does one INSERT.

  * The row is written in the *same transaction* as the decision that
    caused it, so a decision that rolls back takes its notification with
    it. There is no window in which the e-mail outlives the thing it
    announces, and none in which the decision commits and the
    notification is lost — which is why the row is written inside the
    transaction rather than from a transaction.on_commit() hook. A hook
    runs after the commit, so a crash in between would lose the
    notification silently; an INSERT in the transaction cannot.

Nothing here raises either: a template that fails to render is logged
and the caller carries on.
"""

import logging

from django.template.loader import render_to_string

from ..models import EmailOutbox, LeaveStatus, Role, User
from . import balance

logger = logging.getLogger(__name__)


def render_email(template_name, context):
    """
    Render one e-mail template into (subject, body).

    The first non-empty line of the template is the subject; everything
    after it is the body. Keeping both in one file means the subject and
    the wording it announces cannot drift apart.
    """
    rendered = render_to_string(f'emails/{template_name}', context).strip()
    subject, _, body = rendered.partition('\n')
    return subject.strip(), body.strip()


def queue(subject, body, recipients, label=''):
    """
    Put one message in the outbox.

    `label` names the notification, which is what the admin list and the
    failure log lines show.

    Returns the EmailOutbox row, or None when there is nobody to send
    to — not an error: an installation with no CEO address on file simply
    has nobody to notify.
    """
    return EmailOutbox.queue(subject, body, recipients, label=label)


def send_template(template_name, recipients, context, label=''):
    """
    Render a template and queue it. No-op with no recipients.

    Returns the queued row, or None.
    """
    recipients = [address for address in recipients if address]
    if not recipients:
        return None

    try:
        subject, body = render_email(template_name, context)
    except Exception:
        # A broken template must not undo the decision that triggered it.
        logger.exception(
            "Échec de rendu du modèle d'e-mail %s (%s)",
            template_name,
            label or '-',
        )
        return None

    return queue(subject, body, recipients, label=label)


# ------------------------------------------------------------ recipients


def emails_for_role(role):
    """The e-mail addresses of every active account holding `role`."""
    return [
        address
        for address in User.objects.filter(role=role).values_list(
            'email', flat=True
        )
        if address
    ]


def _base_context(leave_request, **extra):
    context = {
        'leave_request': leave_request,
        'employee_name': leave_request.user.get_full_name(),
    }
    context.update(extra)
    return context


# --------------------------------------------------------- notifications


def notify_hr_new_request(leave_request):
    """A new request is waiting for the RH."""
    return send_template(
        'hr_new_request.txt',
        emails_for_role(Role.HR),
        _base_context(
            leave_request,
            balance=balance.balance_summary(leave_request.user),
        ),
        label='nouvelle demande aux RH',
    )


def notify_ceo_pending_decision(leave_request):
    """The RH approved; the Directeur Général has to decide."""
    return send_template(
        'ceo_pending_decision.txt',
        emails_for_role(Role.CEO),
        _base_context(
            leave_request,
            balance=balance.balance_summary(leave_request.user),
        ),
        label='demande à valider au CEO',
    )


def notify_employee(leave_request, message):
    """Tell the employee what happened to their request."""
    return send_template(
        'employee_update.txt',
        [leave_request.user.email],
        _base_context(leave_request, message=message),
        label="mise à jour à l'employé",
    )


def notify_hr_of_ceo_decision(leave_request, approved):
    """Tell the RH who approved it what the CEO decided."""
    reviewer = leave_request.hr_reviewed_by
    if not reviewer:
        return None

    return send_template(
        'hr_ceo_decision.txt',
        [reviewer.email],
        _base_context(
            leave_request,
            status_text='approuvée' if approved else 'rejetée',
        ),
        label='décision CEO aux RH',
    )


def notify_cancellation(leave_request, previous_status=None):
    """
    Tell whoever had the request on their desk that it was withdrawn.

    `previous_status` must be passed in: by the time this runs the status
    is already CANCELLED, so testing it here would never identify a
    request that was sitting with the CEO.
    """
    recipients = []

    reviewer = leave_request.hr_reviewed_by
    if reviewer and reviewer.email:
        recipients.append(reviewer.email)

    if previous_status == LeaveStatus.HR_APPROVED:
        recipients.extend(emails_for_role(Role.CEO))

    return send_template(
        'cancellation.txt',
        recipients,
        _base_context(leave_request),
        label='annulation',
    )
