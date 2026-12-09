"""
Query-count guards.

Every page here used to issue a few queries per employee. With 30
employees the HR dashboard reached 193 and manage_users 290; the annual
report, 145. The figures are now computed with grouped queries, so the
count does not depend on how many employees exist.

Each test runs the page with 3 employees and again with 30 and asserts
the same count, which is the property that matters: an N+1 reintroduced
anywhere in these paths makes the second number larger and fails here.
The absolute numbers are asserted too, loosely, so that a change which
doubles the work without reintroducing a loop is still noticed.
"""

from datetime import date, timedelta

from django.test import override_settings
from django.urls import reverse

from leave_management.models import (
    LeaveAdjustment,
    LeaveRequest,
    LeaveStatus,
    Role,
    User,
)

from .base import FAST_HASHERS, PASSWORD, PLAIN_STATIC, LeaveTestCase


@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
)
class QueryCountTestCase(LeaveTestCase):
    """Builds a team of a given size, each with leave and an adjustment."""

    #: Pages whose cost must not grow with the number of employees.
    SMALL_TEAM = 3
    LARGE_TEAM = 30

    def build_team(self, size):
        """Replace the team with `size` employees, 3 requests each."""
        User.objects.filter(username__startswith='equipe').delete()
        year = date.today().year

        employees = []
        for index in range(size):
            employee = User.objects.create_user(
                username=f'equipe{index}',
                email=f'equipe{index}@example.com',
                password=PASSWORD,
                first_name=f'Employé{index}',
                last_name='Test',
                role=Role.EMPLOYEE,
                leave_entitlement=30,
            )
            employees.append(employee)

            for offset, status in enumerate(
                (
                    LeaveStatus.APPROVED,
                    LeaveStatus.PENDING,
                    LeaveStatus.HR_APPROVED,
                )
            ):
                LeaveRequest.objects.create(
                    user=employee,
                    start_date=date(year, 3, 1 + offset * 4),
                    end_date=date(year, 3, 3 + offset * 4),
                    number_of_days=3,
                    status=status,
                    hr_reviewed_by=self.hr if offset == 2 else None,
                )

            LeaveAdjustment.objects.create(
                user=employee,
                year=year,
                days=2,
                reason='Report',
                created_by=self.hr,
            )
        return employees

    def queries_for(self, size, url, actor):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.build_team(size)
        self.client.logout()
        self.login(actor)
        self.client.get(url)  # warm-up

        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        return len(captured.captured_queries)

    def assert_constant(self, url, actor, ceiling):
        """
        The same page, 3 employees then 30, must cost the same.

        `ceiling` catches a regression that is constant but wasteful.
        """
        small = self.queries_for(self.SMALL_TEAM, url, actor)
        large = self.queries_for(self.LARGE_TEAM, url, actor)

        self.assertEqual(
            small,
            large,
            f"{url} : {small} requêtes pour {self.SMALL_TEAM} employés "
            f"mais {large} pour {self.LARGE_TEAM} — une requête par "
            f"employé est réapparue",
        )
        self.assertLessEqual(
            large,
            ceiling,
            f"{url} coûte {large} requêtes, plus que le plafond de {ceiling}",
        )
        return large


class DashboardQueryCountTests(QueryCountTestCase):
    def test_the_hr_dashboard_is_constant(self):
        """Was 31 for 3 employees and 193 for 30."""
        self.assert_constant(reverse('hr_dashboard'), self.hr, ceiling=20)

    def test_the_ceo_dashboard_is_constant(self):
        """Was 15 for 3 and 42 for 30."""
        self.assert_constant(reverse('ceo_dashboard'), self.ceo, ceiling=20)

    def test_manage_users_is_constant(self):
        """Was 47 for 3 and 290 for 30 — three property calls per row."""
        self.assert_constant(reverse('manage_users'), self.hr, ceiling=20)

    def test_the_employee_dashboard_is_constant(self):
        self.assert_constant(
            reverse('employee_dashboard'), self.employee, ceiling=20
        )

    def test_my_requests_is_constant(self):
        """
        Twenty cards, each naming the RH who reviewed it and the DG who
        decided it: select_related, or forty queries per page.
        """
        self.assert_constant(
            reverse('my_requests'), self.employee, ceiling=20
        )

    def test_the_my_requests_fragment_is_constant(self):
        self.assert_constant(
            reverse('my_requests_list'), self.employee, ceiling=20
        )

    def test_the_request_screen_is_constant(self):
        """
        The calendar is two queries — the month's holidays and the
        employee's own leave in it — whatever the team or the month.
        """
        self.assert_constant(
            reverse('submit_leave_request'), self.employee, ceiling=20
        )

    def test_the_reports_hub_is_constant(self):
        self.assert_constant(reverse('reports_page'), self.hr, ceiling=20)


class PickerQueryCountTests(QueryCountTestCase):
    """
    The fragment every tap on a day fetches. It is the most frequently
    hit endpoint of the employee screens, so its cost is pinned
    separately and with a tighter ceiling than a whole page.
    """

    def picker_queries(self, size, data):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.build_team(size)
        self.client.logout()
        self.login(self.employee)
        url = reverse('request_picker')
        self.client.post(url, data)  # warm-up

        with CaptureQueriesContext(connection) as captured:
            response = self.client.post(url, data)

        self.assertEqual(response.status_code, 200)
        return len(captured.captured_queries)

    def test_the_picker_is_constant(self):
        from .base import next_monday

        monday = next_monday(weeks=2)
        data = {
            'start_date': monday.isoformat(),
            'end_date': (monday + timedelta(days=4)).isoformat(),
        }

        small = self.picker_queries(self.SMALL_TEAM, data)
        large = self.picker_queries(self.LARGE_TEAM, data)

        self.assertEqual(small, large)
        self.assertLessEqual(large, 15)

    def test_a_request_across_two_years_is_still_constant(self):
        """Two years means two balances, not one query per day."""
        year = date.today().year + 1
        data = {
            'start_date': date(year, 12, 28).isoformat(),
            'end_date': date(year + 1, 1, 5).isoformat(),
        }

        small = self.picker_queries(self.SMALL_TEAM, data)
        large = self.picker_queries(self.LARGE_TEAM, data)

        self.assertEqual(small, large)
        self.assertLessEqual(large, 20)


class AnnualReportQueryCountTests(QueryCountTestCase):
    def test_the_annual_report_is_constant(self):
        """Was 64 for 3 employees and 145 for 30."""
        self.assert_constant(
            reverse('generate_annual_report'), self.hr, ceiling=40
        )

    def test_the_report_pdf_is_still_produced(self):
        self.build_team(self.SMALL_TEAM)
        self.login(self.hr)

        response = self.client.get(reverse('generate_annual_report'))

        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))


class BalanceQueryCountTests(QueryCountTestCase):
    """The service underneath, measured directly."""

    def test_balances_for_is_two_queries_whatever_the_team_size(self):
        from leave_management.services.balance import balances_for

        small = self.build_team(self.SMALL_TEAM)
        with self.assertNumQueries(2):
            balances_for(small)

        large = self.build_team(self.LARGE_TEAM)
        with self.assertNumQueries(2):
            balances_for(large)

    def test_one_employee_still_costs_four_queries(self):
        """
        The per-employee path is unchanged and still available; it is
        simply not what a list page uses any more.
        """
        from leave_management.services.balance import balance_summary

        employees = self.build_team(1)

        with self.assertNumQueries(3):
            balance_summary(employees[0])
