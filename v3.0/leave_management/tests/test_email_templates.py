"""
The e-mail wording now lives in templates/emails/*.txt.

These tests pin the French wording that employees, RH and the Directeur
Général actually receive, so a template edit that drops a line or breaks
a placeholder fails here rather than in somebody's inbox.
"""

from datetime import date, timedelta

from django.core import mail
from django.urls import reverse

from leave_management.models import LeaveStatus
from leave_management.services import notifications

from .base import LeaveTestCase, next_monday


class RenderEmailTests(LeaveTestCase):
    def test_the_first_line_becomes_the_subject(self):
        leave = self.make_request(
            self.employee, date(2026, 3, 2), date(2026, 3, 6), days=5
        )

        subject, body = notifications.render_email(
            'cancellation.txt',
            {
                'leave_request': leave,
                'employee_name': self.employee.get_full_name(),
            },
        )

        self.assertEqual(subject, 'Demande annulée - Employe Test')
        self.assertNotIn('Demande annulée -', body)
        self.assertIn("L'employé a annulé sa demande de congé", body)

    def test_the_body_has_no_leading_or_trailing_blank_lines(self):
        leave = self.make_request(
            self.employee, date(2026, 3, 2), date(2026, 3, 6), days=5
        )

        _, body = notifications.render_email(
            'cancellation.txt',
            {
                'leave_request': leave,
                'employee_name': self.employee.get_full_name(),
            },
        )

        self.assertEqual(body, body.strip())


class HRNewRequestEmailTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        mail.outbox = []
        self.leave = self.make_request(
            self.employee, date(2026, 3, 2), date(2026, 3, 6), days=5
        )

    def test_the_wording_is_unchanged(self):
        notifications.notify_hr_new_request(self.leave)

        message = self.delivered_emails()[0]
        self.assertEqual(
            message.subject, 'Nouvelle demande de congé - Employe Test'
        )
        for expected in (
            'Nouvelle demande de congé à examiner :',
            'Employé : Employe Test',
            'Email : employe@example.com',
            'Période : 02/03/2026 au 06/03/2026',
            'Nombre de jours : 5',
            "Solde de l'employé :",
            '- Autorisé : 30 jours',
            'Veuillez examiner cette demande.',
        ):
            with self.subTest(line=expected):
                self.assertIn(expected, message.body)

    def test_a_missing_reason_reads_non_specifiee(self):
        notifications.notify_hr_new_request(self.leave)

        self.assertIn(
            'Raison : Non spécifiée', self.delivered_emails()[0].body
        )

    def test_a_reason_is_included(self):
        self.leave.reason = 'Vacances familiales'
        self.leave.save()

        notifications.notify_hr_new_request(self.leave)

        self.assertIn(
            'Raison : Vacances familiales', self.delivered_emails()[0].body
        )

    def test_it_goes_to_every_hr_address(self):
        other_hr = self.make_user('rh2', 'HR')

        notifications.notify_hr_new_request(self.leave)

        self.assertCountEqual(
            self.delivered_emails()[0].to, [self.hr.email, other_hr.email]
        )

    def test_nothing_is_sent_when_no_hr_has_an_address(self):
        type(self.hr).objects.filter(role='HR').update(email='')

        self.assertFalse(notifications.notify_hr_new_request(self.leave))
        self.assertFalse(self.delivered_emails())


class CEOPendingEmailTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        mail.outbox = []
        from django.utils import timezone

        self.leave = self.make_request(
            self.employee,
            date(2026, 3, 2),
            date(2026, 3, 6),
            days=5,
            status=LeaveStatus.HR_APPROVED,
            hr_reviewed_by=self.hr,
            hr_reviewed_at=timezone.now(),
            hr_notes='Équipe couverte',
        )

    def test_the_wording_is_unchanged(self):
        notifications.notify_ceo_pending_decision(self.leave)

        message = self.delivered_emails()[0]
        self.assertEqual(
            message.subject, 'Demande de congé à approuver - Employe Test'
        )
        for expected in (
            'approuvée par les RH et requiert votre décision finale',
            '=== AVIS DES RH ===',
            'Examiné par : Rh Test',
            'Notes de faisabilité :',
            'Équipe couverte',
            'Veuillez prendre votre décision finale.',
        ):
            with self.subTest(line=expected):
                self.assertIn(expected, message.body)

    def test_the_review_date_is_french_formatted(self):
        notifications.notify_ceo_pending_decision(self.leave)

        from django.utils import timezone

        expected = timezone.localtime(self.leave.hr_reviewed_at)
        self.assertIn(
            f"Date : {expected.strftime('%d/%m/%Y')} à "
            f"{expected.strftime('%H:%M')}",
            self.delivered_emails()[0].body,
        )


class EmployeeUpdateEmailTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        mail.outbox = []
        self.leave = self.make_request(
            self.employee, date(2026, 3, 2), date(2026, 3, 6), days=5
        )

    def test_the_wording_is_unchanged(self):
        notifications.notify_employee(self.leave, 'Un message de test.')

        message = self.delivered_emails()[0]
        self.assertEqual(
            message.subject, 'Mise à jour de votre demande de congé'
        )
        for expected in (
            'Cher/Chère Employe Test,',
            'Un message de test.',
            'Détails de votre demande :',
            '- Période : 02/03/2026 au 06/03/2026',
            '- Nombre de jours : 5',
            '- Statut actuel : En attente RH',
            'Connectez-vous pour voir les détails complets.',
        ):
            with self.subTest(line=expected):
                self.assertIn(expected, message.body)

    def test_the_status_uses_the_short_label_of_the_interface(self):
        """
        Decision 1 of the 4a review: the e-mail says what the page says.

        `get_status_display()` would write "Approuvé RH - En attente
        CEO" here, which no screen shows. The enum label itself is
        unchanged — it is the stored field's choice and the admin's
        wording — so this asserts both halves at once.
        """
        self.leave.status = LeaveStatus.HR_APPROVED
        self.leave.save()

        notifications.notify_employee(self.leave, 'Un message de test.')

        body = self.delivered_emails()[0].body
        self.assertIn('- Statut actuel : Chez le DG', body)
        self.assertNotIn('Approuvé RH - En attente CEO', body)
        self.assertEqual(
            self.leave.get_status_display(), 'Approuvé RH - En attente CEO'
        )

    def test_every_status_reaches_the_inbox_with_its_short_label(self):
        expected = {
            LeaveStatus.PENDING: 'En attente RH',
            LeaveStatus.HR_APPROVED: 'Chez le DG',
            LeaveStatus.APPROVED: 'Approuvé',
            LeaveStatus.REJECTED_BY_HR: 'Refusé (RH)',
            LeaveStatus.REJECTED_BY_CEO: 'Refusé (DG)',
            LeaveStatus.CANCELLED: 'Annulé',
        }

        for status, label in expected.items():
            with self.subTest(status=status):
                mail.outbox = []
                self.leave.status = status
                self.leave.save()

                notifications.notify_employee(self.leave, 'Message.')

                self.assertIn(
                    f'- Statut actuel : {label}',
                    self.delivered_emails()[-1].body,
                )

    def test_nothing_is_sent_without_an_address(self):
        self.employee.email = ''
        self.employee.save()

        self.assertFalse(notifications.notify_employee(self.leave, 'x'))
        self.assertFalse(self.delivered_emails())


class HRDecisionEmailTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        mail.outbox = []
        self.leave = self.make_request(
            self.employee,
            date(2026, 3, 2),
            date(2026, 3, 6),
            days=5,
            status=LeaveStatus.APPROVED,
            hr_reviewed_by=self.hr,
            ceo_decision_by=self.ceo,
        )

    def test_an_approval_reads_approuvee(self):
        notifications.notify_hr_of_ceo_decision(self.leave, approved=True)

        message = self.delivered_emails()[0]
        self.assertEqual(
            message.subject,
            'Décision CEO : Demande approuvée - Employe Test',
        )
        self.assertIn('Décision CEO : APPROUVÉE', message.body)
        self.assertIn('Décidé par : Dg Test', message.body)

    def test_a_refusal_reads_rejetee(self):
        notifications.notify_hr_of_ceo_decision(self.leave, approved=False)

        message = self.delivered_emails()[0]
        self.assertIn('rejetée', message.subject)
        self.assertIn('Décision CEO : REJETÉE', message.body)

    def test_it_goes_to_the_reviewer_only(self):
        self.make_user('rh2', 'HR')

        notifications.notify_hr_of_ceo_decision(self.leave, approved=True)

        self.assertEqual(self.delivered_emails()[0].to, [self.hr.email])

    def test_nothing_is_sent_when_no_reviewer_is_recorded(self):
        self.leave.hr_reviewed_by = None
        self.leave.save()

        self.assertFalse(
            notifications.notify_hr_of_ceo_decision(self.leave, approved=True)
        )
        self.assertFalse(self.delivered_emails())


class CancellationEmailTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        mail.outbox = []
        self.leave = self.make_request(
            self.employee,
            date(2026, 3, 2),
            date(2026, 3, 6),
            days=5,
            status=LeaveStatus.CANCELLED,
            hr_reviewed_by=self.hr,
        )

    def test_the_wording_is_unchanged(self):
        notifications.notify_cancellation(self.leave)

        message = self.delivered_emails()[0]
        self.assertEqual(message.subject, 'Demande annulée - Employe Test')
        self.assertIn("L'employé a annulé sa demande de congé", message.body)
        self.assertIn("Cette demande n'est plus active.", message.body)

    def test_the_ceo_is_told_when_it_was_on_their_desk(self):
        notifications.notify_cancellation(
            self.leave, previous_status=LeaveStatus.HR_APPROVED
        )

        self.assertCountEqual(
            self.delivered_emails()[0].to, [self.hr.email, self.ceo.email]
        )

    def test_the_ceo_is_not_told_about_a_merely_pending_request(self):
        notifications.notify_cancellation(
            self.leave, previous_status=LeaveStatus.PENDING
        )

        self.assertEqual(self.delivered_emails()[0].to, [self.hr.email])


class TemplatesAreUsedByTheViewsTests(LeaveTestCase):
    """The workflow must go through the templates, not past them."""

    def test_the_submit_view_sends_the_templated_hr_email(self):
        self.login(self.employee)
        mail.outbox = []
        start = next_monday()

        self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': (start + timedelta(days=4)).isoformat(),
                'reason': 'Congé',
            },
        )

        self.assertTrue(self.delivered_emails())
        self.assertIn(
            'Nouvelle demande de congé à examiner',
            self.delivered_emails()[0].body,
        )
