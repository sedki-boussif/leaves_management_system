"""Tests for the balance properties on User: used, adjustment, remaining."""

from datetime import date

from leave_management.models import LeaveAdjustment

from .base import LeaveTestCase


class UsedDaysTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.year = date.today().year

    def test_no_requests_means_zero_used(self):
        self.assertEqual(self.employee.used_days, 0)

    def test_only_approved_requests_count(self):
        self.make_request(
            self.employee,
            date(self.year, 3, 2),
            date(self.year, 3, 6),
            status='APPROVED',
            days=5,
        )
        for status in (
            'PENDING',
            'HR_APPROVED',
            'REJECTED_BY_HR',
            'REJECTED_BY_CEO',
            'CANCELLED',
        ):
            self.make_request(
                self.employee,
                date(self.year, 4, 6),
                date(self.year, 4, 10),
                status=status,
                days=5,
            )
        self.assertEqual(self.employee.used_days, 5)

    def test_approved_requests_accumulate(self):
        self.make_request(
            self.employee,
            date(self.year, 3, 2),
            date(self.year, 3, 6),
            status='APPROVED',
            days=5,
        )
        self.make_request(
            self.employee,
            date(self.year, 5, 4),
            date(self.year, 5, 6),
            status='APPROVED',
            days=3,
        )
        self.assertEqual(self.employee.used_days, 8)

    def test_another_employee_requests_are_not_counted(self):
        self.make_request(
            self.other_employee,
            date(self.year, 3, 2),
            date(self.year, 3, 6),
            status='APPROVED',
            days=5,
        )
        self.assertEqual(self.employee.used_days, 0)

    def test_a_previous_year_is_not_counted(self):
        self.make_request(
            self.employee,
            date(self.year - 1, 3, 2),
            date(self.year - 1, 3, 6),
            status='APPROVED',
            days=5,
        )
        self.assertEqual(self.employee.used_days, 0)


class BalanceAdjustmentTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.year = date.today().year

    def test_no_adjustment_means_zero(self):
        self.assertEqual(self.employee.balance_adjustment, 0)

    def test_positive_and_negative_adjustments_are_summed(self):
        self.adjust(5)
        self.adjust(-2)
        self.assertEqual(self.employee.balance_adjustment, 3)

    def test_adjustment_from_another_year_is_ignored(self):
        self.adjust(5, year=self.year - 1)
        self.assertEqual(self.employee.balance_adjustment, 0)

    def test_adjustment_of_another_employee_is_ignored(self):
        self.adjust(5, user=self.other_employee)
        self.assertEqual(self.employee.balance_adjustment, 0)

    def adjust(self, days, user=None, year=None):
        return LeaveAdjustment.objects.create(
            user=user or self.employee,
            year=year if year is not None else self.year,
            days=days,
            reason='Test',
            created_by=self.hr,
        )


class RemainingDaysTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.year = date.today().year

    def test_remaining_equals_entitlement_when_nothing_is_used(self):
        self.assertEqual(self.employee.remaining_days, 30)

    def test_approved_days_are_subtracted(self):
        self.make_request(
            self.employee,
            date(self.year, 3, 2),
            date(self.year, 3, 6),
            status='APPROVED',
            days=5,
        )
        self.assertEqual(self.employee.remaining_days, 25)

    def test_adjustment_is_added_on_top_of_the_entitlement(self):
        LeaveAdjustment.objects.create(
            user=self.employee,
            year=self.year,
            days=4,
            reason='Report',
            created_by=self.hr,
        )
        self.make_request(
            self.employee,
            date(self.year, 3, 2),
            date(self.year, 3, 6),
            status='APPROVED',
            days=5,
        )
        # 30 entitlement + 4 adjusted - 5 used
        self.assertEqual(self.employee.remaining_days, 29)

    def test_negative_adjustment_reduces_the_balance(self):
        LeaveAdjustment.objects.create(
            user=self.employee,
            year=self.year,
            days=-6,
            reason='Correction',
            created_by=self.hr,
        )
        self.assertEqual(self.employee.remaining_days, 24)

    def test_balance_can_go_negative(self):
        self.make_request(
            self.employee,
            date(self.year, 2, 2),
            date(self.year, 3, 31),
            status='APPROVED',
            days=40,
        )
        self.assertEqual(self.employee.remaining_days, -10)
