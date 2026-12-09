"""
The annual report must answer a bad ?year= with an explanation, not a
500, and a broken mail server must be visible in the logs without
blocking an approval.
"""

from datetime import date, timedelta
from unittest.mock import patch

from django.core import mail
from django.urls import reverse

from .base import LeaveTestCase, next_monday


class ReportYearValidationTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.hr)
        self.url = reverse('generate_annual_report')

    def test_no_year_uses_the_current_one(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn(str(date.today().year), response['Content-Disposition'])

    def test_a_valid_year_is_served(self):
        response = self.client.get(self.url, {'year': 2026})

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'rapport_annuel_2026.pdf', response['Content-Disposition']
        )

    def test_a_non_numeric_year_is_explained_not_crashed(self):
        response = self.client.get(self.url, {'year': 'abc'}, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Année invalide')

    def test_an_empty_year_is_explained(self):
        response = self.client.get(self.url, {'year': ''}, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Année invalide')

    def test_an_injection_attempt_is_explained(self):
        response = self.client.get(
            self.url, {'year': "2026; DROP TABLE users"}, follow=True
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Année invalide')

    def test_a_year_before_the_range_is_refused(self):
        response = self.client.get(self.url, {'year': 1999}, follow=True)

        self.assertContains(response, 'hors limites')

    def test_a_year_far_in_the_future_is_refused(self):
        response = self.client.get(self.url, {'year': 99999999}, follow=True)

        self.assertContains(response, 'hors limites')

    def test_a_negative_year_is_refused(self):
        response = self.client.get(self.url, {'year': -2026}, follow=True)

        self.assertContains(response, 'hors limites')

    def test_a_float_year_is_refused(self):
        response = self.client.get(self.url, {'year': '2026.5'}, follow=True)

        self.assertContains(response, 'Année invalide')

    def test_a_refused_year_sends_the_user_back_to_the_reports_page(self):
        response = self.client.get(self.url, {'year': 'abc'})

        self.assertRedirects(response, reverse('reports_page'))

    def test_a_failure_inside_the_generator_is_reported_not_crashed(self):
        with patch(
            'leave_management.pdf_reports.AnnualReportPDF.generate_report',
            side_effect=RuntimeError('reportlab a explosé'),
        ):
            # the report failure is logged by the view, not by the
            # notification service
            with self.assertLogs('leave_management.views', level='ERROR'):
                response = self.client.get(
                    self.url, {'year': 2026}, follow=True
                )

        self.assertEqual(response.status_code, 200)
        # The apostrophe is HTML-escaped in the rendered message.
        self.assertContains(response, 'pas pu être généré')


class EmailIsQueuedNotSentTests(LeaveTestCase):
    """
    The web request must not touch an SMTP server at all.

    Before the outbox, a slow or broken mail server delayed — and its
    exception very nearly undid — an approval. Now the request does one
    INSERT and a systemd timer does the sending a minute later.
    """

    def setUp(self):
        super().setUp()
        start = next_monday()
        self.leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )
        mail.outbox = []

    def approve_as_hr(self):
        self.login(self.hr)
        return self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': 'OK'},
        )

    def test_the_request_queues_and_sends_nothing(self):
        self.approve_as_hr()

        self.assertFalse(
            mail.outbox, "un e-mail a été envoyé pendant la requête"
        )
        self.assertTrue(self.queued_emails())

    def test_an_unreachable_smtp_server_cannot_affect_the_request(self):
        """
        The decisive version of the old test: send_mail is not even
        reachable from the request path, so a broken server cannot block
        or undo the approval.
        """
        with patch(
            'django.core.mail.send_mail',
            side_effect=OSError('SMTP injoignable'),
        ):
            response = self.approve_as_hr()

        self.assertRedirects(response, reverse('hr_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'HR_APPROVED')

    def test_the_queued_message_survives_a_broken_server(self):
        with patch(
            'leave_management.management.commands'
            '.send_queued_emails.send_mail',
            side_effect=OSError('SMTP injoignable'),
        ):
            self.approve_as_hr()
            self.drain_emails()

        queued = self.queued_emails()
        self.assertTrue(queued)
        for row in queued:
            with self.subTest(subject=row.subject):
                self.assertEqual(row.status, 'PENDING')
                self.assertEqual(row.attempts, 1)
                self.assertIn('SMTP injoignable', row.last_error)

    def test_a_failure_is_written_to_the_log(self):
        self.approve_as_hr()

        with patch(
            'leave_management.management.commands'
            '.send_queued_emails.send_mail',
            side_effect=OSError('SMTP injoignable'),
        ):
            with self.assertLogs(
                'leave_management.emails', level='WARNING'
            ) as captured:
                self.drain_emails()

        joined = '\n'.join(captured.output)
        self.assertIn("Échec d'envoi", joined)
        self.assertIn('SMTP injoignable', joined)

    def test_the_log_names_the_notification_that_failed(self):
        self.approve_as_hr()

        with patch(
            'leave_management.management.commands'
            '.send_queued_emails.send_mail',
            side_effect=OSError('SMTP injoignable'),
        ):
            with self.assertLogs(
                'leave_management.emails', level='WARNING'
            ) as captured:
                self.drain_emails()

        joined = '\n'.join(captured.output)
        self.assertTrue('CEO' in joined or "l'employé" in joined, joined)

    def test_a_submission_is_queued_too(self):
        self.login(self.other_employee)
        start = next_monday(weeks=6)

        response = self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': (start + timedelta(days=2)).isoformat(),
            },
        )

        self.assertRedirects(
            response, reverse('dashboard'), target_status_code=302
        )
        self.assertFalse(mail.outbox)
        self.assertTrue(self.queued_emails())

    def test_nothing_is_queued_when_there_is_no_address(self):
        """No recipient is not an error and must not queue an empty row."""
        from leave_management.services.notifications import queue

        self.assertIsNone(queue('Sujet', 'Corps', []))
        self.assertIsNone(queue('Sujet', 'Corps', [None, '']))
        self.assertFalse(self.queued_emails())

    def test_a_rolled_back_decision_queues_nothing(self):
        """
        The reason the row is written inside the transaction rather than
        from an on_commit hook: it rolls back with the decision.
        """
        from django.db import transaction

        from leave_management.services import workflow

        before = len(self.queued_emails())

        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                workflow.hr_review(
                    self.leave.id, self.hr, approve=True, notes='OK'
                )
                raise RuntimeError('quelque chose a échoué après la décision')

        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'PENDING')
        self.assertEqual(len(self.queued_emails()), before)
