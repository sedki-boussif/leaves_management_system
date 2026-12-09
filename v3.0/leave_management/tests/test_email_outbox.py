"""
The e-mail outbox and the command that drains it.

What matters: a queued message is sent exactly once, a failure is
retried with growing delays up to a limit and then given up on with the
error kept, and a run that dies mid-send does not strand the message.
"""

from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.utils import timezone

from leave_management.management.commands import send_queued_emails
from leave_management.models import EmailOutbox

from .base import LeaveTestCase

COMMAND = 'leave_management.management.commands.send_queued_emails.send_mail'


class QueueTests(LeaveTestCase):
    def test_queueing_stores_the_message(self):
        row = EmailOutbox.queue(
            'Sujet', 'Corps', ['a@x.tn', 'b@x.tn'], label='test'
        )

        self.assertEqual(row.status, EmailOutbox.Status.PENDING)
        self.assertEqual(row.recipients, ['a@x.tn', 'b@x.tn'])
        self.assertEqual(row.subject, 'Sujet')
        self.assertEqual(row.attempts, 0)
        self.assertEqual(row.last_error, '')
        self.assertIsNone(row.sent_at)
        self.assertEqual(row.label, 'test')

    def test_blank_addresses_are_dropped(self):
        row = EmailOutbox.queue('S', 'C', ['a@x.tn', '', None, 'b@x.tn'])

        self.assertEqual(row.recipients, ['a@x.tn', 'b@x.tn'])

    def test_no_address_queues_nothing(self):
        self.assertIsNone(EmailOutbox.queue('S', 'C', []))
        self.assertIsNone(EmailOutbox.queue('S', 'C', ['', None]))
        self.assertFalse(EmailOutbox.objects.exists())

    def test_it_is_due_immediately(self):
        row = EmailOutbox.queue('S', 'C', ['a@x.tn'])

        self.assertLessEqual(row.next_attempt_at, timezone.now())


class SendingTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        mail.outbox = []
        self.row = EmailOutbox.queue(
            'Sujet', 'Corps du message', ['a@x.tn', 'b@x.tn'], label='test'
        )

    def test_a_pending_message_is_sent(self):
        call_command('send_queued_emails', verbosity=0)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, 'Sujet')
        self.assertEqual(mail.outbox[0].body, 'Corps du message')
        self.assertCountEqual(mail.outbox[0].to, ['a@x.tn', 'b@x.tn'])

    def test_it_is_marked_sent(self):
        call_command('send_queued_emails', verbosity=0)

        self.row.refresh_from_db()
        self.assertEqual(self.row.status, EmailOutbox.Status.SENT)
        self.assertEqual(self.row.attempts, 1)
        self.assertIsNotNone(self.row.sent_at)
        self.assertEqual(self.row.last_error, '')

    def test_a_second_run_does_not_send_it_again(self):
        call_command('send_queued_emails', verbosity=0)
        call_command('send_queued_emails', verbosity=0)

        self.assertEqual(len(mail.outbox), 1)

    def test_an_empty_queue_is_a_no_op(self):
        call_command('send_queued_emails', verbosity=0)
        mail.outbox = []

        call_command('send_queued_emails', verbosity=0)

        self.assertFalse(mail.outbox)

    def test_a_message_not_yet_due_is_left_alone(self):
        self.row.next_attempt_at = timezone.now() + timedelta(minutes=10)
        self.row.save()

        call_command('send_queued_emails', verbosity=0)

        self.assertFalse(mail.outbox)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, EmailOutbox.Status.PENDING)

    def test_dry_run_sends_nothing(self):
        call_command('send_queued_emails', '--dry-run', verbosity=0)

        self.assertFalse(mail.outbox)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, EmailOutbox.Status.PENDING)
        self.assertEqual(self.row.attempts, 0)

    def test_the_limit_is_respected(self):
        for index in range(5):
            EmailOutbox.queue(f'Sujet {index}', 'C', ['c@x.tn'])

        call_command('send_queued_emails', '--limit', '3', verbosity=0)

        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(
            EmailOutbox.objects.filter(
                status=EmailOutbox.Status.PENDING
            ).count(),
            3,  # 6 queued, 3 sent
        )


class RetryTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        mail.outbox = []
        self.row = EmailOutbox.queue(
            'Sujet', 'Corps', ['a@x.tn'], label='test'
        )

    def fail_once(self):
        with patch(COMMAND, side_effect=OSError('SMTP injoignable')):
            call_command('send_queued_emails', verbosity=0)
        self.row.refresh_from_db()

    def test_a_failure_goes_back_to_pending(self):
        self.fail_once()

        self.assertEqual(self.row.status, EmailOutbox.Status.PENDING)
        self.assertEqual(self.row.attempts, 1)

    def test_the_error_is_kept(self):
        self.fail_once()

        self.assertIn('SMTP injoignable', self.row.last_error)
        self.assertIn('OSError', self.row.last_error)

    def test_the_retry_is_delayed(self):
        self.fail_once()

        self.assertGreater(self.row.next_attempt_at, timezone.now())

    def test_the_delay_grows_with_each_failure(self):
        delays = []
        for _ in range(4):
            self.row.next_attempt_at = timezone.now() - timedelta(minutes=1)
            self.row.save(update_fields=['next_attempt_at'])
            self.fail_once()
            delays.append(self.row.next_attempt_at - timezone.now())

        minutes = [round(delay.total_seconds() / 60) for delay in delays]
        self.assertEqual(minutes, list(send_queued_emails.BACKOFF_MINUTES))
        self.assertEqual(
            minutes, sorted(minutes), 'les délais doivent croître'
        )

    def test_it_is_given_up_on_after_five_attempts(self):
        for _ in range(send_queued_emails.MAX_ATTEMPTS):
            self.row.next_attempt_at = timezone.now() - timedelta(minutes=1)
            self.row.save(update_fields=['next_attempt_at'])
            self.fail_once()

        self.assertEqual(self.row.status, EmailOutbox.Status.FAILED)
        self.assertEqual(self.row.attempts, send_queued_emails.MAX_ATTEMPTS)
        self.assertIn('SMTP injoignable', self.row.last_error)

    def test_a_failed_message_is_not_retried(self):
        self.row.status = EmailOutbox.Status.FAILED
        self.row.save()

        call_command('send_queued_emails', verbosity=0)

        self.assertFalse(mail.outbox)

    def test_giving_up_is_logged_as_an_error(self):
        for _ in range(send_queued_emails.MAX_ATTEMPTS - 1):
            self.row.next_attempt_at = timezone.now() - timedelta(minutes=1)
            self.row.save(update_fields=['next_attempt_at'])
            self.fail_once()

        self.row.next_attempt_at = timezone.now() - timedelta(minutes=1)
        self.row.save(update_fields=['next_attempt_at'])

        with patch(COMMAND, side_effect=OSError('SMTP injoignable')):
            with self.assertLogs(
                'leave_management.emails', level='ERROR'
            ) as captured:
                call_command('send_queued_emails', verbosity=0)

        self.assertIn('abandonné', '\n'.join(captured.output))

    def test_a_recovered_server_sends_the_message(self):
        self.fail_once()
        self.row.next_attempt_at = timezone.now() - timedelta(minutes=1)
        self.row.save(update_fields=['next_attempt_at'])

        call_command('send_queued_emails', verbosity=0)

        self.row.refresh_from_db()
        self.assertEqual(self.row.status, EmailOutbox.Status.SENT)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.row.attempts, 2)


class StaleSendingTests(LeaveTestCase):
    """
    A run that dies between claiming a row and finishing the send leaves
    it in SENDING. Nothing would pick it up again, so each run returns
    the old ones to the queue first.
    """

    def setUp(self):
        super().setUp()
        mail.outbox = []
        self.row = EmailOutbox.queue('Sujet', 'Corps', ['a@x.tn'])

    def strand(self, minutes_ago):
        EmailOutbox.objects.filter(pk=self.row.pk).update(
            status=EmailOutbox.Status.SENDING,
            attempts=1,
            next_attempt_at=timezone.now() - timedelta(minutes=minutes_ago),
        )

    def test_a_long_stranded_message_is_requeued_and_sent(self):
        self.strand(send_queued_emails.STALE_SENDING_MINUTES + 1)

        call_command('send_queued_emails', verbosity=0)

        self.row.refresh_from_db()
        self.assertEqual(self.row.status, EmailOutbox.Status.SENT)
        self.assertEqual(len(mail.outbox), 1)

    def test_a_recently_claimed_message_is_left_alone(self):
        """Another run may still be sending it."""
        self.strand(1)

        call_command('send_queued_emails', verbosity=0)

        self.row.refresh_from_db()
        self.assertEqual(self.row.status, EmailOutbox.Status.SENDING)
        self.assertFalse(mail.outbox)


class ClaimingTests(LeaveTestCase):
    def test_claiming_moves_the_row_out_of_pending(self):
        row = EmailOutbox.queue('Sujet', 'Corps', ['a@x.tn'])
        command = send_queued_emails.Command()

        claimed = command.claim(row.pk)

        self.assertIsNotNone(claimed)
        self.assertEqual(claimed.status, EmailOutbox.Status.SENDING)
        self.assertEqual(claimed.attempts, 1)

    def test_a_row_cannot_be_claimed_twice(self):
        row = EmailOutbox.queue('Sujet', 'Corps', ['a@x.tn'])
        command = send_queued_emails.Command()

        self.assertIsNotNone(command.claim(row.pk))
        self.assertIsNone(
            command.claim(row.pk),
            'deux exécutions ne doivent pas envoyer le même message',
        )

    def test_the_attempt_is_counted_before_the_send(self):
        """
        So a message that crashes the process mid-send still counts as an
        attempt and cannot loop for ever.
        """
        row = EmailOutbox.queue('Sujet', 'Corps', ['a@x.tn'])
        command = send_queued_emails.Command()

        command.claim(row.pk)

        row.refresh_from_db()
        self.assertEqual(row.attempts, 1)


class AdminTests(LeaveTestCase):
    def test_the_outbox_is_visible_and_read_only(self):
        from leave_management.admin import EmailOutboxAdmin

        self.assertFalse(
            EmailOutboxAdmin.has_add_permission(
                EmailOutboxAdmin(EmailOutbox, None), None
            )
        )
        self.assertFalse(
            EmailOutboxAdmin.has_change_permission(
                EmailOutboxAdmin(EmailOutbox, None), None
            )
        )

    def test_the_superuser_can_open_the_changelist(self):
        EmailOutbox.queue('Sujet', 'Corps', ['a@x.tn'], label='test')
        self.superuser.is_staff = True
        self.superuser.save()
        self.login(self.superuser)

        response = self.client.get(
            '/etoile-formation-conge/admin/leave_management/emailoutbox/'
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sujet')
