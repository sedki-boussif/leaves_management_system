"""
The Directeur Général's comment: optional on every decision, and
carried through to the audit log, the e-mail and the employee's
dashboard wherever one is given.
"""

from datetime import timedelta

from django.core import mail
from django.urls import reverse

from leave_management.forms import CEODecisionForm
from leave_management.models import AuditLog

from .base import LeaveTestCase, next_monday


class CEODecisionFormTests(LeaveTestCase):
    def test_the_form_has_a_notes_field(self):
        self.assertIn('notes', CEODecisionForm().fields)

    def test_approval_without_a_comment_is_valid(self):
        form = CEODecisionForm(data={'decision': 'approve', 'notes': ''})
        self.assertTrue(form.is_valid(), form.errors)

    def test_approval_with_a_comment_is_valid(self):
        form = CEODecisionForm(
            data={'decision': 'approve', 'notes': 'Bon congé'}
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['notes'], 'Bon congé')

    def test_refusal_without_a_comment_is_valid(self):
        """Optional on refusal too: the decision is the CEO's to explain."""
        form = CEODecisionForm(data={'decision': 'reject', 'notes': ''})

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['notes'], '')

    def test_a_whitespace_only_comment_is_stored_as_empty(self):
        form = CEODecisionForm(data={'decision': 'reject', 'notes': '    '})

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['notes'], '')

    def test_refusal_with_a_comment_is_valid(self):
        form = CEODecisionForm(
            data={'decision': 'reject', 'notes': 'Période critique'}
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_the_comment_is_stripped(self):
        form = CEODecisionForm(
            data={'decision': 'reject', 'notes': '  Trop de monde  '}
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['notes'], 'Trop de monde')


class CEOCommentIsSavedTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        start = next_monday()
        self.leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
            hr_notes='Avis RH favorable',
        )
        self.login(self.ceo)
        mail.outbox = []

    def decide(self, decision, notes):
        return self.client.post(
            reverse('ceo_review_request', args=[self.leave.id]),
            {'decision': decision, 'notes': notes},
        )

    def test_an_approval_comment_is_stored_in_ceo_notes(self):
        self.decide('approve', 'Profitez-en bien')

        self.leave.refresh_from_db()
        self.assertEqual(self.leave.ceo_notes, 'Profitez-en bien')

    def test_a_refusal_comment_is_stored_in_ceo_notes(self):
        self.decide('reject', 'Clôture comptable en cours')

        self.leave.refresh_from_db()
        self.assertEqual(self.leave.ceo_notes, 'Clôture comptable en cours')
        self.assertEqual(self.leave.status, 'REJECTED_BY_CEO')

    def test_a_refusal_without_a_comment_goes_through(self):
        response = self.decide('reject', '')

        self.assertRedirects(response, reverse('ceo_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'REJECTED_BY_CEO')
        self.assertEqual(self.leave.ceo_notes, '')

    def test_a_refusal_without_a_comment_still_logs_something(self):
        self.decide('reject', '')

        log = AuditLog.objects.get(action='CEO_REJECTED')
        self.assertEqual(log.notes, 'Rejeté par le CEO')

    def test_a_refusal_without_a_comment_sends_no_empty_motif(self):
        self.decide('reject', '')

        employee_mails = [
            m for m in self.delivered_emails() if self.employee.email in m.to
        ]
        self.assertTrue(employee_mails)
        self.assertNotIn('Motif', employee_mails[0].body)
        self.assertIn('rejetée par le CEO', employee_mails[0].body)

    def test_the_comment_is_in_the_audit_log(self):
        self.decide('reject', 'Clôture comptable')

        log = AuditLog.objects.get(action='CEO_REJECTED')
        self.assertEqual(log.notes, 'Clôture comptable')
        self.assertEqual(log.performed_by, self.ceo)

    def test_an_approval_comment_is_in_the_audit_log(self):
        self.decide('approve', 'Accordé avec plaisir')

        log = AuditLog.objects.get(action='CEO_APPROVED')
        self.assertEqual(log.notes, 'Accordé avec plaisir')

    def test_an_approval_without_a_comment_still_logs_something(self):
        self.decide('approve', '')

        log = AuditLog.objects.get(action='CEO_APPROVED')
        self.assertEqual(log.notes, 'Approuvé par le CEO')

    def test_the_refusal_comment_is_in_the_employee_email(self):
        self.decide('reject', 'Clôture comptable en cours')

        employee_mails = [
            m for m in self.delivered_emails() if self.employee.email in m.to
        ]
        self.assertTrue(employee_mails, "aucun e-mail envoyé à l'employé")
        self.assertIn('Clôture comptable en cours', employee_mails[0].body)
        self.assertIn('Motif', employee_mails[0].body)

    def test_the_approval_comment_is_in_the_employee_email(self):
        self.decide('approve', 'Profitez-en bien')

        employee_mails = [
            m for m in self.delivered_emails() if self.employee.email in m.to
        ]
        self.assertTrue(employee_mails)
        self.assertIn('Profitez-en bien', employee_mails[0].body)
        self.assertIn('Commentaire du CEO', employee_mails[0].body)

    def test_an_approval_without_a_comment_sends_no_empty_section(self):
        self.decide('approve', '')

        employee_mails = [
            m for m in self.delivered_emails() if self.employee.email in m.to
        ]
        self.assertTrue(employee_mails)
        self.assertNotIn('Commentaire du CEO', employee_mails[0].body)


class CEOCommentOnTheDashboardTests(LeaveTestCase):
    def test_the_employee_sees_the_refusal_reason(self):
        start = next_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='REJECTED_BY_CEO',
            hr_reviewed_by=self.hr,
            ceo_decision_by=self.ceo,
            ceo_notes='Clôture comptable en cours',
        )
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'Clôture comptable en cours')
        # The shared request card labels the two comments "Avis RH" and
        # "Décision DG" (4a's component); the old table wrote "RH :" and
        # "Directeur Général :". Same information, one wording for every
        # screen.
        self.assertContains(response, 'Décision DG')

    def test_the_employee_sees_an_approval_comment(self):
        start = next_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='APPROVED',
            ceo_decision_by=self.ceo,
            ceo_notes='Profitez-en bien',
        )
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'Profitez-en bien')

    def test_the_employee_also_sees_the_hr_notes(self):
        start = next_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='REJECTED_BY_HR',
            hr_reviewed_by=self.hr,
            hr_notes='Trop de monde absent',
        )
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'Trop de monde absent')
        self.assertContains(response, 'Avis RH')

    def test_nothing_is_shown_when_there_is_no_comment(self):
        start = next_monday()
        self.make_request(self.employee, start, start + timedelta(days=4))
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertNotContains(response, 'Décision DG')

    def test_the_ceo_screen_offers_the_comment_field(self):
        start = next_monday()
        leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
        )
        self.login(self.ceo)

        response = self.client.get(
            reverse('ceo_review_request', args=[leave.id])
        )

        self.assertContains(response, 'name="notes"')
        self.assertContains(response, 'Optionnel')
