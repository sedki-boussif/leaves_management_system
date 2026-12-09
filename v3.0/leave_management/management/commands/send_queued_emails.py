"""
Drain the e-mail outbox.

Run by a systemd timer once a minute; see docs/DEPLOY_VPS.md part C.
Safe to run by hand at any time, and safe to run while the timer is
active: each row is claimed before it is sent, so two runs never send
the same message twice.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from leave_management.models import EmailOutbox

logger = logging.getLogger('leave_management.emails')

#: Attempts before a message is given up on.
MAX_ATTEMPTS = 5

#: Minutes to wait before attempt n+1, indexed by the attempt that just
#: failed. Growing delays so a dead SMTP server is not hammered every
#: minute, and a transient failure is still retried quickly.
BACKOFF_MINUTES = (1, 5, 15, 60)

#: A row left in SENDING this long is assumed to belong to a run that
#: died mid-send, and is returned to the queue.
STALE_SENDING_MINUTES = 15


class Command(BaseCommand):
    help = (
        "Envoyer les e-mails en attente dans la file (EmailOutbox), "
        "avec réessais et délais croissants."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--limit',
            type=int,
            default=100,
            help="Nombre maximal de messages traités en une exécution.",
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help="Lister ce qui serait envoyé, sans rien envoyer.",
        )

    def handle(self, *args, **options):
        requeued = self.requeue_stale()
        if requeued:
            self.stdout.write(
                f"{requeued} message(s) bloqué(s) remis dans la file."
            )

        due = EmailOutbox.objects.filter(
            status=EmailOutbox.Status.PENDING,
            next_attempt_at__lte=timezone.now(),
        ).order_by('created_at')[: options['limit']]

        ids = list(due.values_list('pk', flat=True))

        if not ids:
            if options['verbosity'] >= 2:
                self.stdout.write("Aucun e-mail en attente.")
            return

        if options['dry_run']:
            for row in EmailOutbox.objects.filter(pk__in=ids):
                self.stdout.write(
                    f"[essai] {row.subject} -> {', '.join(row.recipients)}"
                )
            return

        sent = failed = 0
        for pk in ids:
            message = self.claim(pk)
            if message is None:
                continue  # another run took it

            if self.send(message, verbosity=options['verbosity']):
                sent += 1
            else:
                failed += 1

        summary = f"{sent} envoyé(s), {failed} en échec."
        if failed:
            self.stdout.write(self.style.WARNING(summary))
        else:
            self.stdout.write(self.style.SUCCESS(summary))

    # ---------------------------------------------------------- claiming

    def requeue_stale(self):
        """
        Return to PENDING any row left in SENDING by a run that died.

        Without this a crash mid-send would strand the message for ever:
        it is not PENDING, so nothing picks it up again.
        """
        threshold = timezone.now() - timedelta(minutes=STALE_SENDING_MINUTES)
        return EmailOutbox.objects.filter(
            status=EmailOutbox.Status.SENDING,
            next_attempt_at__lte=threshold,
        ).update(
            status=EmailOutbox.Status.PENDING,
            last_error='Reprise après une exécution interrompue.',
        )

    def claim(self, pk):
        """
        Take ownership of one row, or return None if somebody else has.

        The claim is a single UPDATE guarded by the current status, so it
        is atomic on any database: exactly one caller can move a row out
        of PENDING. The attempt counter is incremented here rather than
        after sending, so a message that crashes the process mid-send
        still counts as an attempt and cannot loop for ever.
        """
        with transaction.atomic():
            claimed = EmailOutbox.objects.filter(
                pk=pk, status=EmailOutbox.Status.PENDING
            ).update(
                status=EmailOutbox.Status.SENDING,
                attempts=F('attempts') + 1,
                next_attempt_at=timezone.now(),
            )
            if not claimed:
                return None
            return EmailOutbox.objects.get(pk=pk)

    # ----------------------------------------------------------- sending

    def send(self, message, verbosity=1):
        """Send one claimed message and record what happened."""
        try:
            send_mail(
                message.subject,
                message.body,
                settings.DEFAULT_FROM_EMAIL,
                message.recipients,
                fail_silently=False,
            )
        except Exception as error:
            self.record_failure(message, error)
            return False

        message.status = EmailOutbox.Status.SENT
        message.sent_at = timezone.now()
        message.last_error = ''
        message.save(update_fields=['status', 'sent_at', 'last_error'])

        if verbosity >= 2:
            self.stdout.write(
                f"envoyé: {message.subject} -> {', '.join(message.recipients)}"
            )
        return True

    def record_failure(self, message, error):
        """Schedule a retry, or give up after MAX_ATTEMPTS."""
        message.last_error = f"{type(error).__name__}: {error}"[:2000]

        if message.attempts >= MAX_ATTEMPTS:
            message.status = EmailOutbox.Status.FAILED
            logger.error(
                "E-mail abandonné après %s tentatives (%s) à %s : %s",
                message.attempts,
                message.label or message.subject,
                ', '.join(message.recipients),
                message.last_error,
            )
        else:
            delay = BACKOFF_MINUTES[
                min(message.attempts - 1, len(BACKOFF_MINUTES) - 1)
            ]
            message.status = EmailOutbox.Status.PENDING
            message.next_attempt_at = timezone.now() + timedelta(minutes=delay)
            logger.warning(
                "Échec d'envoi (%s) à %s, tentative %s/%s, nouvel essai "
                "dans %s min : %s",
                message.label or message.subject,
                ', '.join(message.recipients),
                message.attempts,
                MAX_ATTEMPTS,
                delay,
                message.last_error,
            )

        message.save(
            update_fields=[
                'status',
                'attempts',
                'last_error',
                'next_attempt_at',
            ]
        )
        self.stderr.write(f"échec: {message.subject} ({message.last_error})")
