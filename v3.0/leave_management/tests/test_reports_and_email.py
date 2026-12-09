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
        self.assertIn(str(date.today().year),
                      response['Content-Disposition'])

    def test_a_valid_year_is_served(self):
        response = self.client.get(self.url, {'year': 2026})

        self.assertEqual(response.status_code, 200)
        self.assertIn('rapport_annuel_2026.pdf',
                      response['Content-Disposition'])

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


class EmailFailureTests(LeaveTestCase):
    """
    fail_silently=True hid every mail problem: a wrong SMTP password
    meant nobody was notified of anything, and nothing said so.
    """

    def setUp(self):
        super().setUp()
        start = next_monday()
        self.leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )
        mail.outbox = []

    def test_a_working_mail_server_sends_the_notification(self):
        self.login(self.hr)

        self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': 'OK'},
        )

        self.assertTrue(mail.outbox)

    def test_a_broken_mail_server_does_not_block_the_approval(self):
        self.login(self.hr)

        with patch('leave_management.services.notifications.send_mail',
                   side_effect=OSError('SMTP injoignable')):
            with self.assertLogs('leave_management.services.notifications', level='ERROR'):
                response = self.client.post(
                    reverse('hr_review_request', args=[self.leave.id]),
                    {'decision': 'approve', 'notes': 'OK'},
                )

        self.assertRedirects(response, reverse('hr_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'HR_APPROVED')

    def test_a_broken_mail_server_is_written_to_the_log(self):
        self.login(self.hr)

        with patch('leave_management.services.notifications.send_mail',
                   side_effect=OSError('SMTP injoignable')):
            with self.assertLogs('leave_management.services.notifications', level='ERROR') as captured:
                self.client.post(
                    reverse('hr_review_request', args=[self.leave.id]),
                    {'decision': 'approve', 'notes': 'OK'},
                )

        joined = '\n'.join(captured.output)
        self.assertIn("Échec d'envoi d'e-mail", joined)
        self.assertIn('SMTP injoignable', joined)

    def test_a_ceo_decision_survives_a_broken_mail_server(self):
        self.leave.status = 'HR_APPROVED'
        self.leave.hr_reviewed_by = self.hr
        self.leave.save()
        self.login(self.ceo)

        with patch('leave_management.services.notifications.send_mail',
                   side_effect=OSError('SMTP injoignable')):
            with self.assertLogs('leave_management.services.notifications', level='ERROR'):
                self.client.post(
                    reverse('ceo_review_request', args=[self.leave.id]),
                    {'decision': 'approve', 'notes': 'Accordé'},
                )

        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'APPROVED')

    def test_a_submission_survives_a_broken_mail_server(self):
        self.login(self.other_employee)
        start = next_monday(weeks=6)

        with patch('leave_management.services.notifications.send_mail',
                   side_effect=OSError('SMTP injoignable')):
            with self.assertLogs('leave_management.services.notifications', level='ERROR'):
                response = self.client.post(
                    reverse('submit_leave_request'),
                    {'start_date': start.isoformat(),
                     'end_date': (start + timedelta(days=2)).isoformat()},
                )

        self.assertRedirects(response, reverse('dashboard'),
                             target_status_code=302)
        self.assertTrue(
            self.other_employee.leave_requests.filter(
                status='PENDING'
            ).exists()
        )

    def test_nothing_is_sent_when_there_is_no_address(self):
        """No recipient is not an error and must not be logged as one."""
        from leave_management.services.notifications import deliver

        self.assertFalse(deliver('Sujet', 'Corps', []))
        self.assertFalse(deliver('Sujet', 'Corps', [None, '']))
        self.assertFalse(mail.outbox)

    def test_the_log_names_the_notification_that_failed(self):
        self.login(self.hr)

        with patch('leave_management.services.notifications.send_mail',
                   side_effect=OSError('SMTP injoignable')):
            with self.assertLogs('leave_management.services.notifications', level='ERROR') as captured:
                self.client.post(
                    reverse('hr_review_request', args=[self.leave.id]),
                    {'decision': 'approve', 'notes': 'OK'},
                )

        joined = '\n'.join(captured.output)
        self.assertTrue(
            'CEO' in joined or "l'employé" in joined, joined
        )
