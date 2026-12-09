"""Every action on a leave request must leave an AuditLog entry behind."""

from datetime import timedelta

from django.urls import reverse

from leave_management.models import AuditLog

from .base import LeaveTestCase, next_monday


class AuditLogTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.start = next_monday()
        self.end = self.start + timedelta(days=4)

    def logs(self, leave, action=None):
        qs = AuditLog.objects.filter(leave_request=leave)
        if action:
            qs = qs.filter(action=action)
        return qs

    def test_submission_is_logged(self):
        self.login(self.employee)
        self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': self.start.isoformat(),
                'end_date': self.end.isoformat(),
                'reason': 'Congé',
            },
        )

        log = AuditLog.objects.get()
        self.assertEqual(log.action, 'SUBMITTED')
        self.assertEqual(log.performed_by, self.employee)
        self.assertIn('5 jours', log.notes)
        self.assertIsNotNone(log.performed_at)

    def test_hr_approval_is_logged_with_its_notes(self):
        leave = self.make_request(self.employee, self.start, self.end)
        self.login(self.hr)

        self.client.post(
            reverse('hr_review_request', args=[leave.id]),
            {'decision': 'approve', 'notes': 'Équipe disponible'},
        )

        log = self.logs(leave, 'HR_APPROVED').get()
        self.assertEqual(log.performed_by, self.hr)
        self.assertEqual(log.notes, 'Équipe disponible')

    def test_hr_approval_without_notes_is_still_logged(self):
        leave = self.make_request(self.employee, self.start, self.end)
        self.login(self.hr)

        self.client.post(
            reverse('hr_review_request', args=[leave.id]),
            {'decision': 'approve', 'notes': ''},
        )

        log = self.logs(leave, 'HR_APPROVED').get()
        self.assertEqual(log.notes, 'Aucune note fournie')

    def test_hr_rejection_is_logged(self):
        leave = self.make_request(self.employee, self.start, self.end)
        self.login(self.hr)

        self.client.post(
            reverse('hr_review_request', args=[leave.id]),
            {'decision': 'reject', 'notes': 'Trop de monde absent'},
        )

        log = self.logs(leave, 'HR_REJECTED').get()
        self.assertEqual(log.performed_by, self.hr)
        self.assertEqual(log.notes, 'Trop de monde absent')

    def test_ceo_approval_is_logged(self):
        leave = self.make_request(
            self.employee,
            self.start,
            self.end,
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
        )
        self.login(self.ceo)

        self.client.post(
            reverse('ceo_review_request', args=[leave.id]),
            {'decision': 'approve', 'notes': ''},
        )

        log = self.logs(leave, 'CEO_APPROVED').get()
        self.assertEqual(log.performed_by, self.ceo)

    def test_ceo_rejection_is_logged(self):
        leave = self.make_request(
            self.employee,
            self.start,
            self.end,
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
        )
        self.login(self.ceo)

        self.client.post(
            reverse('ceo_review_request', args=[leave.id]),
            {'decision': 'reject', 'notes': 'Non'},
        )

        log = self.logs(leave, 'CEO_REJECTED').get()
        self.assertEqual(log.performed_by, self.ceo)

    def test_cancellation_is_logged(self):
        leave = self.make_request(self.employee, self.start, self.end)
        self.login(self.employee)

        self.client.post(reverse('cancel_leave_request', args=[leave.id]))

        log = self.logs(leave, 'CANCELLED').get()
        self.assertEqual(log.performed_by, self.employee)
        self.assertEqual(log.notes, "Annulé par l'employé")

    def test_a_refused_submission_leaves_no_log(self):
        self.login(self.employee)
        self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': self.end.isoformat(),
                'end_date': self.start.isoformat(),
            },
        )
        self.assertFalse(AuditLog.objects.exists())

    def test_the_full_flow_leaves_three_logs_in_order(self):
        leave = self.make_request(self.employee, self.start, self.end)
        AuditLog.objects.create(
            leave_request=leave,
            action='SUBMITTED',
            performed_by=self.employee,
            notes='Demande soumise',
        )

        self.login(self.hr)
        self.client.post(
            reverse('hr_review_request', args=[leave.id]),
            {'decision': 'approve', 'notes': 'OK'},
        )
        self.client.logout()

        self.login(self.ceo)
        self.client.post(
            reverse('ceo_review_request', args=[leave.id]),
            {'decision': 'approve', 'notes': ''},
        )

        self.assertEqual(
            [log.action for log in self.logs(leave).order_by('performed_at')],
            ['SUBMITTED', 'HR_APPROVED', 'CEO_APPROVED'],
        )

    def test_audit_logs_survive_in_the_default_ordering(self):
        leave = self.make_request(self.employee, self.start, self.end)
        AuditLog.objects.create(
            leave_request=leave,
            action='SUBMITTED',
            performed_by=self.employee,
        )
        AuditLog.objects.create(
            leave_request=leave,
            action='CANCELLED',
            performed_by=self.employee,
        )
        # Meta.ordering puts the most recent first.
        self.assertEqual(AuditLog.objects.first().action, 'CANCELLED')
