"""
End-to-end tests for the two-stage approval workflow:
submit -> HR review -> CEO decision, plus the rejection and
cancellation paths.
"""

from datetime import timedelta

from django.urls import reverse

from leave_management.models import LeaveRequest

from .base import LeaveTestCase, next_monday


class SubmitRequestTests(LeaveTestCase):
    def test_employee_submits_a_request(self):
        self.login(self.employee)
        start = next_monday()
        end = start + timedelta(days=4)

        response = self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': end.isoformat(),
                'reason': 'Congé annuel',
            },
        )

        self.assertRedirects(
            response, reverse('dashboard'), target_status_code=302
        )
        leave = LeaveRequest.objects.get(user=self.employee)
        self.assertEqual(leave.status, 'PENDING')
        self.assertEqual(leave.number_of_days, 5)
        self.assertEqual(leave.reason, 'Congé annuel')

    def test_start_date_in_the_past_is_refused(self):
        self.login(self.employee)
        start = next_monday() - timedelta(weeks=3)

        response = self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': (start + timedelta(days=2)).isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(LeaveRequest.objects.exists())

    def test_end_date_before_start_date_is_refused(self):
        self.login(self.employee)
        start = next_monday()

        response = self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': (start - timedelta(days=3)).isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(LeaveRequest.objects.exists())

    def test_range_without_a_working_day_is_refused(self):
        self.login(self.employee)
        sunday = next_monday() - timedelta(days=1)

        response = self.client.post(
            reverse('submit_leave_request'),
            {'start_date': sunday.isoformat(), 'end_date': sunday.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(LeaveRequest.objects.exists())

    def test_request_larger_than_the_balance_is_refused(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=2)
        self.login(small)
        start = next_monday()

        response = self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': (start + timedelta(days=4)).isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(LeaveRequest.objects.exists())


class HRReviewTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.start = next_monday()
        self.leave = self.make_request(
            self.employee, self.start, self.start + timedelta(days=4)
        )

    def test_hr_approves_and_the_request_moves_to_the_ceo(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': 'Équipe couverte'},
        )

        self.assertRedirects(response, reverse('hr_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'HR_APPROVED')
        self.assertEqual(self.leave.hr_reviewed_by, self.hr)
        self.assertIsNotNone(self.leave.hr_reviewed_at)
        self.assertEqual(self.leave.hr_notes, 'Équipe couverte')

    def test_hr_rejects_and_the_request_stops_there(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'reject', 'notes': 'Période de forte activité'},
        )

        self.assertRedirects(response, reverse('hr_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'REJECTED_BY_HR')
        self.assertEqual(self.leave.hr_reviewed_by, self.hr)
        self.assertEqual(self.leave.hr_notes, 'Période de forte activité')
        self.assertIsNotNone(self.leave.decision_at)

    def test_hr_approval_without_notes_is_accepted(self):
        self.login(self.hr)

        self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': ''},
        )

        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'HR_APPROVED')
        self.assertEqual(self.leave.hr_notes, '')

    def test_an_already_reviewed_request_cannot_be_reviewed_again(self):
        self.leave.status = 'HR_APPROVED'
        self.leave.save()
        self.login(self.hr)

        response = self.client.get(
            reverse('hr_review_request', args=[self.leave.id])
        )

        self.assertRedirects(response, reverse('hr_dashboard'))


class CEODecisionTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.start = next_monday()
        self.leave = self.make_request(
            self.employee,
            self.start,
            self.start + timedelta(days=4),
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
            hr_notes='Avis RH favorable',
        )

    def test_ceo_approves_and_the_request_is_final(self):
        self.login(self.ceo)

        response = self.client.post(
            reverse('ceo_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': 'Bon congé'},
        )

        self.assertRedirects(response, reverse('ceo_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'APPROVED')
        self.assertEqual(self.leave.ceo_decision_by, self.ceo)
        self.assertIsNotNone(self.leave.ceo_decision_at)

    def test_ceo_approval_consumes_the_balance(self):
        self.login(self.ceo)
        year = self.leave.start_date.year
        self.assertEqual(self.employee.used_days_in_year(year), 0)

        self.client.post(
            reverse('ceo_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': ''},
        )

        # Charged to the leave's own year: run in late December, the
        # request falls in January and the current-year properties would
        # legitimately read zero.
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.used_days_in_year(year), 5)
        self.assertEqual(self.employee.remaining_days_in_year(year), 25)

    def test_ceo_rejects(self):
        self.login(self.ceo)

        response = self.client.post(
            reverse('ceo_review_request', args=[self.leave.id]),
            {'decision': 'reject', 'notes': 'Refusé pour raison de service'},
        )

        self.assertRedirects(response, reverse('ceo_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'REJECTED_BY_CEO')
        self.assertEqual(self.leave.ceo_decision_by, self.ceo)

    def test_a_pending_request_is_not_offered_to_the_ceo(self):
        self.leave.status = 'PENDING'
        self.leave.save()
        self.login(self.ceo)

        response = self.client.get(
            reverse('ceo_review_request', args=[self.leave.id])
        )

        self.assertRedirects(response, reverse('ceo_dashboard'))


class CancellationTests(LeaveTestCase):
    def test_employee_cancels_a_pending_request(self):
        start = next_monday()
        leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )
        self.login(self.employee)

        response = self.client.post(
            reverse('cancel_leave_request', args=[leave.id])
        )

        self.assertRedirects(
            response, reverse('dashboard'), target_status_code=302
        )
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'CANCELLED')
        self.assertIsNotNone(leave.decision_at)

    def test_employee_cancels_an_hr_approved_request(self):
        start = next_monday()
        leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
        )
        self.login(self.employee)

        self.client.post(reverse('cancel_leave_request', args=[leave.id]))

        leave.refresh_from_db()
        self.assertEqual(leave.status, 'CANCELLED')

    def test_an_approved_request_cannot_be_cancelled(self):
        start = next_monday()
        leave = self.make_request(
            self.employee, start, start + timedelta(days=4), status='APPROVED'
        )
        self.login(self.employee)

        self.client.post(reverse('cancel_leave_request', args=[leave.id]))

        leave.refresh_from_db()
        self.assertEqual(leave.status, 'APPROVED')

    def test_an_employee_cannot_cancel_someone_elses_request(self):
        start = next_monday()
        leave = self.make_request(
            self.other_employee, start, start + timedelta(days=4)
        )
        self.login(self.employee)

        response = self.client.post(
            reverse('cancel_leave_request', args=[leave.id])
        )

        self.assertEqual(response.status_code, 404)
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'PENDING')

    def test_cancelling_requires_post(self):
        start = next_monday()
        leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )
        self.login(self.employee)

        response = self.client.get(
            reverse('cancel_leave_request', args=[leave.id])
        )

        self.assertEqual(response.status_code, 405)


class FullFlowTests(LeaveTestCase):
    def test_submit_then_hr_approve_then_ceo_approve(self):
        start = next_monday()
        end = start + timedelta(days=4)

        self.login(self.employee)
        self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': end.isoformat(),
                'reason': 'Vacances',
            },
        )
        leave = LeaveRequest.objects.get(user=self.employee)
        self.assertEqual(leave.status, 'PENDING')
        self.client.logout()

        self.login(self.hr)
        self.client.post(
            reverse('hr_review_request', args=[leave.id]),
            {'decision': 'approve', 'notes': 'OK pour les RH'},
        )
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'HR_APPROVED')
        self.client.logout()

        self.login(self.ceo)
        self.client.post(
            reverse('ceo_review_request', args=[leave.id]),
            {'decision': 'approve', 'notes': ''},
        )
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'APPROVED')

        self.assertEqual(
            [log.action for log in leave.audit_logs.order_by('performed_at')],
            ['SUBMITTED', 'HR_APPROVED', 'CEO_APPROVED'],
        )
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.remaining_days_in_year(start.year), 25)

    def test_the_employee_dashboard_lists_the_request(self):
        start = next_monday()
        self.make_request(self.employee, start, start + timedelta(days=4))
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['leave_requests']), 1)

    def test_the_hr_dashboard_lists_pending_requests(self):
        start = next_monday()
        self.make_request(self.employee, start, start + timedelta(days=4))
        self.login(self.hr)

        response = self.client.get(reverse('hr_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['pending_requests']), 1)

    def test_the_ceo_dashboard_lists_hr_approved_requests(self):
        start = next_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
        )
        self.login(self.ceo)

        response = self.client.get(reverse('ceo_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['hr_approved_requests']), 1)
