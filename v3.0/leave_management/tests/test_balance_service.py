"""
services.balance: the bulk path and the holiday-loading optimisation.

The per-employee figures are covered by test_balance.py and
test_year_boundary.py. What matters here is that the bulk version agrees
with the single version exactly, and that neither issues more queries
than it needs to.
"""

from datetime import date

from leave_management.models import (
    LeaveAdjustment,
    LeaveStatus,
)
from leave_management.services import balance

from .base import LeaveTestCase


class HolidayLoadingTests(LeaveTestCase):
    def test_holidays_in_range_returns_a_set_of_dates(self):
        self.make_holiday(date(2026, 3, 4), 'Férié')
        self.make_holiday(date(2026, 9, 1), 'Hors période')

        found = balance.holidays_in_range(date(2026, 3, 1), date(2026, 3, 31))

        self.assertEqual(found, {date(2026, 3, 4)})

    def test_an_inverted_range_costs_no_query(self):
        with self.assertNumQueries(0):
            self.assertEqual(
                balance.holidays_in_range(date(2026, 3, 31), date(2026, 3, 1)),
                set(),
            )

    def test_calculate_leave_days_loads_holidays_once_per_call(self):
        with self.assertNumQueries(1):
            balance.calculate_leave_days(date(2026, 3, 2), date(2026, 3, 6))

    def test_passing_holidays_in_avoids_the_query_entirely(self):
        holidays = {date(2026, 3, 4)}

        with self.assertNumQueries(0):
            days = balance.calculate_leave_days(
                date(2026, 3, 2), date(2026, 3, 6), holidays=holidays
            )

        self.assertEqual(days, 4)

    def test_a_preloaded_set_gives_the_same_answer_as_a_query(self):
        self.make_holiday(date(2026, 3, 4), 'Férié')

        queried = balance.calculate_leave_days(
            date(2026, 3, 2), date(2026, 3, 6)
        )
        preloaded = balance.calculate_leave_days(
            date(2026, 3, 2),
            date(2026, 3, 6),
            holidays=balance.holidays_in_range(
                date(2026, 3, 2), date(2026, 3, 6)
            ),
        )

        self.assertEqual(queried, preloaded, 4)

    def test_single_year_requests_need_no_holiday_query(self):
        """
        A request inside one year keeps its stored number_of_days, so the
        holiday table is never consulted for it.
        """
        requests = [
            self.make_request(
                self.employee,
                date(2026, 3, 2),
                date(2026, 3, 6),
                status=LeaveStatus.APPROVED,
                days=5,
            )
        ]

        with self.assertNumQueries(0):
            total = balance.total_working_days_in_year(requests, 2026)

        self.assertEqual(total, 5)

    def test_a_year_spanning_request_loads_the_holidays_once(self):
        requests = [
            self.make_request(
                self.employee,
                date(2026, 12, 28),
                date(2027, 1, 5),
                status=LeaveStatus.APPROVED,
            )
        ]

        with self.assertNumQueries(1):
            total = balance.total_working_days_in_year(requests, 2026)

        self.assertEqual(total, 4)

    def test_many_spanning_requests_still_load_the_holidays_once(self):
        requests = [
            self.make_request(
                self.employee,
                date(2026, 12, 28),
                date(2027, 1, 5),
                status=LeaveStatus.APPROVED,
            ),
            self.make_request(
                self.other_employee,
                date(2026, 12, 20),
                date(2027, 1, 10),
                status=LeaveStatus.APPROVED,
            ),
        ]

        with self.assertNumQueries(1):
            balance.total_working_days_in_year(requests, 2026)


class BalancesForTests(LeaveTestCase):
    """The bulk path must agree with the single path, employee by employee."""

    def setUp(self):
        super().setUp()
        self.year = 2026
        self.employees = [
            self.make_user(f'bulk{i}', 'EMPLOYEE', entitlement=20 + i)
            for i in range(5)
        ]
        for index, emp in enumerate(self.employees):
            self.make_request(
                emp,
                date(self.year, 3, 2),
                date(self.year, 3, 6),
                status=LeaveStatus.APPROVED,
                days=5,
            )
            if index % 2 == 0:
                self.make_request(
                    emp,
                    date(self.year, 5, 4),
                    date(self.year, 5, 6),
                    status=LeaveStatus.PENDING,
                    days=3,
                )
            if index % 3 == 0:
                LeaveAdjustment.objects.create(
                    user=emp,
                    year=self.year,
                    days=index + 1,
                    reason='Report',
                    created_by=self.hr,
                )

    def test_it_agrees_with_the_single_employee_version(self):
        bulk = balance.balances_for(self.employees, self.year)

        for emp in self.employees:
            with self.subTest(employee=emp.username):
                one = balance.balance_summary(emp, self.year)
                self.assertEqual(bulk[emp.pk], one)

    def test_an_empty_list_costs_no_query(self):
        with self.assertNumQueries(0):
            self.assertEqual(balance.balances_for([], self.year), {})

    def test_it_uses_two_queries_for_five_employees(self):
        """Requests and adjustments, once each; no holidays needed."""
        with self.assertNumQueries(2):
            balance.balances_for(self.employees, self.year)

    def test_the_query_count_does_not_grow_with_the_list(self):
        more = [
            self.make_user(f'extra{i}', 'EMPLOYEE', entitlement=30)
            for i in range(25)
        ]
        for emp in more:
            self.make_request(
                emp,
                date(self.year, 4, 6),
                date(self.year, 4, 10),
                status=LeaveStatus.APPROVED,
                days=5,
            )

        with self.assertNumQueries(2):
            balance.balances_for(self.employees + more, self.year)

    def test_an_employee_with_nothing_still_gets_a_summary(self):
        fresh = self.make_user('vierge', 'EMPLOYEE', entitlement=30)

        summaries = balance.balances_for([fresh], self.year)

        self.assertEqual(
            summaries[fresh.pk],
            {
                'year': self.year,
                'entitlement': 30,
                'adjustment': 0,
                'used': 0,
                'remaining': 30,
                'pending': 0,
                'available': 30,
            },
        )

    def test_refused_and_cancelled_requests_are_excluded(self):
        emp = self.make_user('refuse', 'EMPLOYEE', entitlement=30)
        for status in (
            LeaveStatus.REJECTED_BY_HR,
            LeaveStatus.REJECTED_BY_CEO,
            LeaveStatus.CANCELLED,
        ):
            self.make_request(
                emp,
                date(self.year, 6, 1),
                date(self.year, 6, 5),
                status=status,
                days=5,
            )

        summary = balance.balances_for([emp], self.year)[emp.pk]

        self.assertEqual(summary['used'], 0)
        self.assertEqual(summary['pending'], 0)
        self.assertEqual(summary['available'], 30)

    def test_another_year_is_not_counted(self):
        emp = self.make_user('autreannee', 'EMPLOYEE', entitlement=30)
        self.make_request(
            emp,
            date(self.year - 1, 6, 1),
            date(self.year - 1, 6, 5),
            status=LeaveStatus.APPROVED,
            days=5,
        )

        summary = balance.balances_for([emp], self.year)[emp.pk]

        self.assertEqual(summary['used'], 0)

    def test_a_year_spanning_request_is_split_in_the_bulk_path_too(self):
        emp = self.make_user('frontiere2', 'EMPLOYEE', entitlement=30)
        self.make_request(
            emp,
            date(2026, 12, 28),
            date(2027, 1, 5),
            status=LeaveStatus.APPROVED,
        )

        self.assertEqual(balance.balances_for([emp], 2026)[emp.pk]['used'], 4)
        self.assertEqual(balance.balances_for([emp], 2027)[emp.pk]['used'], 4)

    def test_the_bulk_path_loads_holidays_once_when_needed(self):
        emp = self.make_user('frontiere3', 'EMPLOYEE', entitlement=30)
        self.make_request(
            emp,
            date(2026, 12, 28),
            date(2027, 1, 5),
            status=LeaveStatus.APPROVED,
        )

        # requests + holidays + adjustments
        with self.assertNumQueries(3):
            balance.balances_for([emp], 2026)
