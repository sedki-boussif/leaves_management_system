"""
Two people acting on the same request at the same time.

The status is re-read under a row lock inside the transaction, so the
second decision is refused instead of silently overwriting the first.
"""

from datetime import timedelta

from django.urls import reverse

from leave_management.models import AuditLog, LeaveRequest

from .base import LeaveTestCase, next_monday


class ConcurrentHRReviewTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        start = next_monday()
        self.leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )
        self.other_hr = self.make_user('rh2', 'HR')

    def test_a_second_hr_decision_is_refused(self):
        """
        Both RH load the page while the request is PENDING. The first
        approves; the second's POST must not overwrite that.
        """
        self.login(self.hr)
        self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': 'Premier avis'},
        )
        self.client.logout()

        self.login(self.other_hr)
        response = self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'reject', 'notes': 'Second avis'},
        )

        self.assertRedirects(response, reverse('hr_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'HR_APPROVED')
        self.assertEqual(self.leave.hr_reviewed_by, self.hr)
        self.assertEqual(self.leave.hr_notes, 'Premier avis')

    def test_only_one_audit_entry_is_written(self):
        self.login(self.hr)
        self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': 'Premier avis'},
        )
        self.client.logout()

        self.login(self.other_hr)
        self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'reject', 'notes': 'Second avis'},
        )

        self.assertEqual(
            AuditLog.objects.filter(leave_request=self.leave).count(), 1
        )

    def test_the_second_reviewer_is_told_what_happened(self):
        self.login(self.hr)
        self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': 'Premier avis'},
        )
        self.client.logout()

        self.login(self.other_hr)
        response = self.client.post(
            reverse('hr_review_request', args=[self.leave.id]),
            {'decision': 'reject', 'notes': 'Second avis'},
            follow=True,
        )

        # The guard at the top of the view catches the ordinary case; the
        # locked re-check below catches the true race, within the
        # milliseconds the first transaction is open.
        self.assertContains(response, "déjà été traitée")


class ConcurrentCEODecisionTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        start = next_monday()
        self.leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
        )
        self.other_ceo = self.make_user('dg2', 'CEO')

    def test_a_second_ceo_decision_is_refused(self):
        self.login(self.ceo)
        self.client.post(
            reverse('ceo_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': 'Accordé'},
        )
        self.client.logout()

        self.login(self.other_ceo)
        response = self.client.post(
            reverse('ceo_review_request', args=[self.leave.id]),
            {'decision': 'reject', 'notes': 'Refusé finalement'},
        )

        self.assertRedirects(response, reverse('ceo_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'APPROVED')
        self.assertEqual(self.leave.ceo_decision_by, self.ceo)
        self.assertEqual(self.leave.ceo_notes, 'Accordé')

    def test_a_cancelled_request_cannot_then_be_approved(self):
        """The employee cancels while the CEO has the page open."""
        self.leave.status = 'CANCELLED'
        self.leave.save()

        self.login(self.ceo)
        response = self.client.post(
            reverse('ceo_review_request', args=[self.leave.id]),
            {'decision': 'approve', 'notes': ''},
        )

        self.assertRedirects(response, reverse('ceo_dashboard'))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'CANCELLED')


class ConcurrentCancellationTests(LeaveTestCase):
    def test_an_approved_request_cannot_be_cancelled_after_the_fact(self):
        """
        The employee has the dashboard open and presses Annuler just
        after the CEO approved: the approval must stand.
        """
        start = next_monday()
        leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status='APPROVED',
        )
        self.login(self.employee)

        response = self.client.post(
            reverse('cancel_leave_request', args=[leave.id]), follow=True
        )

        leave.refresh_from_db()
        self.assertEqual(leave.status, 'APPROVED')
        self.assertContains(response, "ne peut plus être annulée")

    def test_cancelling_twice_writes_one_audit_entry(self):
        start = next_monday()
        leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )
        self.login(self.employee)

        url = reverse('cancel_leave_request', args=[leave.id])
        self.client.post(url)
        self.client.post(url)

        leave.refresh_from_db()
        self.assertEqual(leave.status, 'CANCELLED')
        self.assertEqual(
            AuditLog.objects.filter(
                leave_request=leave, action='CANCELLED'
            ).count(),
            1,
        )


class ConcurrentSubmissionTests(LeaveTestCase):
    def test_two_identical_submissions_produce_one_request(self):
        """
        The second submission overlaps the first, which the overlap check
        catches inside the same transaction.
        """
        self.login(self.employee)
        start = next_monday()
        payload = {
            'start_date': start.isoformat(),
            'end_date': (start + timedelta(days=4)).isoformat(),
            'reason': 'Double clic',
        }

        self.client.post(reverse('submit_leave_request'), payload)
        self.client.post(reverse('submit_leave_request'), payload)

        self.assertEqual(
            LeaveRequest.objects.filter(user=self.employee).count(), 1
        )


class LockedRequestTests(LeaveTestCase):
    """
    The re-check that closes the race window itself. The HTTP tests above
    exercise the guard at the top of the view; this one exercises the
    check made under the row lock, which is what catches two decisions
    landing inside the same few milliseconds.
    """

    def setUp(self):
        super().setUp()
        start = next_monday()
        self.leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )

    def test_an_unchanged_request_is_returned(self):
        from django.db import transaction

        from leave_management.services.workflow import locked_request

        with transaction.atomic():
            found = locked_request(self.leave.id, 'PENDING')

        self.assertEqual(found, self.leave)

    def test_a_request_whose_status_moved_is_refused(self):
        from django.db import transaction

        from leave_management.services.workflow import locked_request

        LeaveRequest.objects.filter(pk=self.leave.pk).update(
            status='HR_APPROVED'
        )

        with transaction.atomic():
            found = locked_request(self.leave.id, 'PENDING')

        self.assertIsNone(found)

    def test_a_deleted_request_is_refused(self):
        from django.db import transaction

        from leave_management.services.workflow import locked_request

        request_id = self.leave.id
        self.leave.delete()

        with transaction.atomic():
            found = locked_request(request_id, 'PENDING')

        self.assertIsNone(found)

    def test_the_lock_helper_adapts_to_the_database(self):
        """
        PostgreSQL takes a real FOR UPDATE lock; SQLite has none and
        serialises writes instead, so the clause is simply omitted there.
        """
        from django.db import connection

        from leave_management.services.workflow import lock_rows

        locked = lock_rows(LeaveRequest.objects.all())
        expected = connection.features.has_select_for_update

        self.assertEqual(bool(locked.query.select_for_update), expected)
