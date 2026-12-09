"""
services.workflow: the six transitions, called directly.

The HTTP-level behaviour is covered by test_workflow.py and
test_concurrency.py. These tests pin the service contract — which
transitions are legal, what each one writes, and that a refusal leaves
the database untouched.
"""

from datetime import timedelta

from django.core import mail

from leave_management.models import (
    AuditAction,
    AuditLog,
    LeaveRequest,
    LeaveStatus,
)
from leave_management.services import workflow

from .base import LeaveTestCase, next_monday


class SubmitTests(LeaveTestCase):
    def new_request(self, user=None, start=None, days=4):
        start = start or next_monday()
        return LeaveRequest(
            user=user or self.employee,
            start_date=start,
            end_date=start + timedelta(days=days),
            number_of_days=days + 1,
        )

    def test_a_valid_request_becomes_pending(self):
        leave = workflow.submit(self.employee, self.new_request())

        self.assertEqual(leave.status, LeaveStatus.PENDING)
        self.assertIsNotNone(leave.pk)

    def test_it_writes_the_audit_entry(self):
        leave = workflow.submit(self.employee, self.new_request())

        log = AuditLog.objects.get(leave_request=leave)
        self.assertEqual(log.action, AuditAction.SUBMITTED)
        self.assertEqual(log.performed_by, self.employee)
        self.assertIn('5 jours', log.notes)

    def test_it_notifies_hr(self):
        mail.outbox = []

        workflow.submit(self.employee, self.new_request())

        self.assertTrue(self.delivered_emails())
        self.assertIn(self.hr.email, self.delivered_emails()[0].to)

    def test_an_overlap_is_refused_and_writes_nothing(self):
        first = next_monday()
        self.make_request(self.employee, first, first + timedelta(days=4))
        before = LeaveRequest.objects.count()
        mail.outbox = []

        with self.assertRaises(workflow.TransitionRefused) as refusal:
            workflow.submit(self.employee, self.new_request(start=first))

        self.assertIn('déjà une demande', str(refusal.exception))
        self.assertEqual(LeaveRequest.objects.count(), before)
        self.assertFalse(self.delivered_emails())

    def test_an_over_balance_request_is_refused_and_writes_nothing(self):
        small = self.make_user('petit2', 'EMPLOYEE', entitlement=2)
        mail.outbox = []

        with self.assertRaises(workflow.TransitionRefused) as refusal:
            workflow.submit(small, self.new_request(user=small))

        self.assertIn('Solde insuffisant', str(refusal.exception))
        self.assertFalse(LeaveRequest.objects.filter(user=small).exists())
        self.assertFalse(AuditLog.objects.exists())
        self.assertFalse(self.delivered_emails())


class HRReviewTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        start = next_monday()
        self.leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )

    def test_approval_moves_it_to_the_ceo(self):
        leave = workflow.hr_review(
            self.leave.id, self.hr, approve=True, notes='Équipe couverte'
        )

        self.assertEqual(leave.status, LeaveStatus.HR_APPROVED)
        self.assertEqual(leave.hr_reviewed_by, self.hr)
        self.assertIsNotNone(leave.hr_reviewed_at)
        self.assertEqual(leave.hr_notes, 'Équipe couverte')

    def test_approval_writes_the_audit_entry(self):
        workflow.hr_review(self.leave.id, self.hr, approve=True, notes='OK')

        log = AuditLog.objects.get(action=AuditAction.HR_APPROVED)
        self.assertEqual(log.notes, 'OK')
        self.assertEqual(log.performed_by, self.hr)

    def test_approval_without_notes_records_a_placeholder(self):
        workflow.hr_review(self.leave.id, self.hr, approve=True, notes='')

        log = AuditLog.objects.get(action=AuditAction.HR_APPROVED)
        self.assertEqual(log.notes, 'Aucune note fournie')

    def test_approval_notifies_the_ceo_and_the_employee(self):
        mail.outbox = []

        workflow.hr_review(self.leave.id, self.hr, approve=True)

        recipients = [
            address for m in self.delivered_emails() for address in m.to
        ]
        self.assertIn(self.ceo.email, recipients)
        self.assertIn(self.employee.email, recipients)

    def test_refusal_stops_the_request(self):
        leave = workflow.hr_review(
            self.leave.id, self.hr, approve=False, notes='Trop de monde'
        )

        self.assertEqual(leave.status, LeaveStatus.REJECTED_BY_HR)
        self.assertIsNotNone(leave.decision_at)
        self.assertEqual(
            AuditLog.objects.get().action, AuditAction.HR_REJECTED
        )

    def test_the_refusal_reason_reaches_the_employee(self):
        mail.outbox = []

        workflow.hr_review(
            self.leave.id, self.hr, approve=False, notes='Trop de monde'
        )

        body = self.delivered_emails()[0].body
        self.assertIn('rejetée par les RH', body)
        self.assertIn('Trop de monde', body)

    def test_a_request_already_decided_is_refused(self):
        workflow.hr_review(self.leave.id, self.hr, approve=True)

        with self.assertRaises(workflow.TransitionRefused) as refusal:
            workflow.hr_review(self.leave.id, self.hr, approve=False)

        self.assertIn("vient d'être traitée", str(refusal.exception))
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, LeaveStatus.HR_APPROVED)

    def test_a_missing_request_is_refused(self):
        with self.assertRaises(workflow.TransitionRefused):
            workflow.hr_review(999999, self.hr, approve=True)


class CEODecisionTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        start = next_monday()
        self.leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.HR_APPROVED,
            hr_reviewed_by=self.hr,
        )

    def test_approval_is_final(self):
        leave = workflow.ceo_decide(
            self.leave.id, self.ceo, approve=True, notes='Bon congé'
        )

        self.assertEqual(leave.status, LeaveStatus.APPROVED)
        self.assertEqual(leave.ceo_decision_by, self.ceo)
        self.assertEqual(leave.ceo_notes, 'Bon congé')
        self.assertIsNotNone(leave.ceo_decision_at)

    def test_the_legacy_columns_are_still_written(self):
        """The Django admin displays decision_at and decision_by."""
        leave = workflow.ceo_decide(self.leave.id, self.ceo, approve=True)

        self.assertIsNotNone(leave.decision_at)
        self.assertEqual(leave.decision_by, self.ceo)

    def test_refusal_keeps_the_comment(self):
        leave = workflow.ceo_decide(
            self.leave.id, self.ceo, approve=False, notes='Clôture comptable'
        )

        self.assertEqual(leave.status, LeaveStatus.REJECTED_BY_CEO)
        self.assertEqual(leave.ceo_notes, 'Clôture comptable')
        self.assertEqual(AuditLog.objects.get().notes, 'Clôture comptable')

    def test_a_blank_comment_is_stripped_and_defaults_the_log(self):
        leave = workflow.ceo_decide(
            self.leave.id, self.ceo, approve=False, notes='   '
        )

        self.assertEqual(leave.ceo_notes, '')
        self.assertEqual(AuditLog.objects.get().notes, 'Rejeté par le CEO')

    def test_both_parties_are_notified(self):
        mail.outbox = []

        workflow.ceo_decide(self.leave.id, self.ceo, approve=True)

        recipients = [
            address for m in self.delivered_emails() for address in m.to
        ]
        self.assertIn(self.employee.email, recipients)
        self.assertIn(self.hr.email, recipients)

    def test_a_pending_request_is_not_the_ceo_s_to_decide(self):
        self.leave.status = LeaveStatus.PENDING
        self.leave.save()

        with self.assertRaises(workflow.TransitionRefused):
            workflow.ceo_decide(self.leave.id, self.ceo, approve=True)

    def test_a_cancelled_request_cannot_be_approved(self):
        self.leave.status = LeaveStatus.CANCELLED
        self.leave.save()

        with self.assertRaises(workflow.TransitionRefused):
            workflow.ceo_decide(self.leave.id, self.ceo, approve=True)

        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, LeaveStatus.CANCELLED)


class CancelTests(LeaveTestCase):
    def test_a_pending_request_can_be_cancelled(self):
        start = next_monday()
        leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )

        cancelled = workflow.cancel(leave.id, self.employee)

        self.assertEqual(cancelled.status, LeaveStatus.CANCELLED)
        self.assertIsNotNone(cancelled.decision_at)
        self.assertEqual(AuditLog.objects.get().action, AuditAction.CANCELLED)

    def test_an_hr_approved_request_can_be_cancelled(self):
        start = next_monday()
        leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.HR_APPROVED,
            hr_reviewed_by=self.hr,
        )

        workflow.cancel(leave.id, self.employee)

        leave.refresh_from_db()
        self.assertEqual(leave.status, LeaveStatus.CANCELLED)

    def test_cancelling_an_hr_approved_request_tells_the_ceo(self):
        start = next_monday()
        leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.HR_APPROVED,
            hr_reviewed_by=self.hr,
        )
        mail.outbox = []

        workflow.cancel(leave.id, self.employee)

        recipients = [
            address for m in self.delivered_emails() for address in m.to
        ]
        self.assertIn(self.ceo.email, recipients)
        self.assertIn(self.hr.email, recipients)

    def test_cancelling_a_merely_pending_request_does_not_tell_the_ceo(self):
        start = next_monday()
        leave = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )
        mail.outbox = []

        workflow.cancel(leave.id, self.employee)

        recipients = [
            address for m in self.delivered_emails() for address in m.to
        ]
        self.assertNotIn(self.ceo.email, recipients)

    def test_an_approved_request_cannot_be_cancelled(self):
        start = next_monday()
        leave = self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.APPROVED,
        )

        with self.assertRaises(workflow.TransitionRefused) as refusal:
            workflow.cancel(leave.id, self.employee)

        self.assertIn('ne peut plus être annulée', str(refusal.exception))
        leave.refresh_from_db()
        self.assertEqual(leave.status, LeaveStatus.APPROVED)

    def test_somebody_else_s_request_cannot_be_cancelled(self):
        start = next_monday()
        leave = self.make_request(
            self.other_employee, start, start + timedelta(days=4)
        )

        with self.assertRaises(workflow.TransitionRefused):
            workflow.cancel(leave.id, self.employee)

        leave.refresh_from_db()
        self.assertEqual(leave.status, LeaveStatus.PENDING)


class EveryTransitionIsAuditedTests(LeaveTestCase):
    """
    The point of gathering the transitions: none of them can change a
    status without also writing an audit entry.
    """

    def test_the_full_flow_leaves_three_entries(self):
        start = next_monday()
        leave = workflow.submit(
            self.employee,
            LeaveRequest(
                user=self.employee,
                start_date=start,
                end_date=start + timedelta(days=4),
                number_of_days=5,
            ),
        )
        workflow.hr_review(leave.id, self.hr, approve=True, notes='OK')
        workflow.ceo_decide(leave.id, self.ceo, approve=True)

        self.assertEqual(
            [
                log.action
                for log in AuditLog.objects.filter(
                    leave_request=leave
                ).order_by('performed_at')
            ],
            [
                AuditAction.SUBMITTED,
                AuditAction.HR_APPROVED,
                AuditAction.CEO_APPROVED,
            ],
        )

    def test_every_refusal_path_is_audited(self):
        for approve_hr, expected in (
            (False, AuditAction.HR_REJECTED),
            (True, AuditAction.CEO_REJECTED),
        ):
            with self.subTest(expected=expected):
                AuditLog.objects.all().delete()
                LeaveRequest.objects.all().delete()
                start = next_monday()
                leave = self.make_request(
                    self.employee, start, start + timedelta(days=4)
                )
                workflow.hr_review(
                    leave.id, self.hr, approve=approve_hr, notes='motif'
                )
                if approve_hr:
                    workflow.ceo_decide(
                        leave.id, self.ceo, approve=False, notes='motif'
                    )

                self.assertTrue(
                    AuditLog.objects.filter(action=expected).exists()
                )
