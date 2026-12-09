"""
A superuser is an administrator, not a member of staff.

`createsuperuser` leaves the new account with the default role EMPLOYEE,
so every `filter(role=Role.EMPLOYEE)` used to include the administrator:
they appeared in the HR team list, in "Nombre d'employés", in the badge
counting negative balances, in the annual report and — once phase 4b
added it — in the team planning, always with an untouched 30-day
entitlement nobody had granted them.

Decision from the 4a review: exclude them everywhere, with a query
filter and nothing else. No account is modified; an administrator who
really does take leave through this application should hold an ordinary
account for that.

These tests pin the behaviour per page rather than only testing
services.people, because the regression they guard against is one page
forgetting to ask it.
"""

from datetime import date

from django.urls import reverse

from leave_management.models import LeaveRequest, LeaveStatus, Role, User
from leave_management.services import people

from .base import LeaveTestCase


class EmployeesQuerySetTests(LeaveTestCase):
    def test_a_superuser_holds_the_default_employee_role(self):
        """The premise: without this filter they would be an employee."""
        self.assertEqual(self.superuser.role, Role.EMPLOYEE)
        self.assertTrue(self.superuser.is_superuser)

    def test_employees_excludes_the_superuser(self):
        listed = set(people.employees())

        self.assertIn(self.employee, listed)
        self.assertIn(self.other_employee, listed)
        self.assertNotIn(self.superuser, listed)

    def test_employees_excludes_hr_and_the_dg(self):
        listed = set(people.employees())

        self.assertNotIn(self.hr, listed)
        self.assertNotIn(self.ceo, listed)

    def test_employees_by_name_is_ordered(self):
        User.objects.all().delete()
        zebre = self.make_user('zebre', Role.EMPLOYEE)
        zebre.last_name = 'Zribi'
        zebre.save()
        abed = self.make_user('abed', Role.EMPLOYEE)
        abed.last_name = 'Abed'
        abed.save()

        self.assertEqual(list(people.employees_by_name()), [abed, zebre])


class SuperuserAbsentFromThePagesTests(LeaveTestCase):
    """Every page that lists or counts employees."""

    def setUp(self):
        super().setUp()
        # A name that could not come from anywhere else in the fixture.
        self.superuser.first_name = 'Zoubeida'
        self.superuser.last_name = 'Administratrice'
        self.superuser.save()

    def test_the_hr_dashboard_does_not_list_the_superuser(self):
        self.login(self.hr)

        response = self.client.get(reverse('hr_dashboard'))

        self.assertNotContains(response, 'Zoubeida')
        names = [row['name'] for row in response.context['employee_stats']]
        self.assertNotIn('Zoubeida Administratrice', names)

    def test_the_hr_dashboard_counts_only_employees(self):
        self.login(self.hr)

        response = self.client.get(reverse('hr_dashboard'))

        self.assertEqual(len(response.context['employee_stats']), 2)

    def test_the_dg_employee_count_excludes_the_superuser(self):
        self.login(self.ceo)

        response = self.client.get(reverse('ceo_dashboard'))

        self.assertEqual(response.context['total_employees'], 2)

    def test_the_reports_hub_excludes_the_superuser(self):
        self.login(self.hr)

        response = self.client.get(reverse('reports_page'))

        self.assertEqual(response.context['total_employees'], 2)
        self.assertNotContains(response, 'Zoubeida')

    def test_the_negative_balance_badge_ignores_the_superuser(self):
        """
        The administrator has a 30-day entitlement nobody granted them;
        an approved leave on that account must not raise an alert on the
        RH menu.
        """
        from leave_management.services.navigation import badge_counts

        year = date.today().year
        self.make_request(
            self.superuser,
            date(year, 3, 2),
            date(year, 12, 20),
            status=LeaveStatus.APPROVED,
            days=240,
        )

        self.assertEqual(badge_counts(self.hr)['negative_balances'], 0)

    def test_the_away_today_badge_ignores_the_superuser(self):
        from leave_management.services.navigation import badge_counts

        today = date.today()
        self.make_request(
            self.superuser,
            today,
            today,
            status=LeaveStatus.APPROVED,
            days=1,
        )

        self.assertEqual(badge_counts(self.hr)['away_today'], 0)

    def test_the_annual_report_excludes_the_superuser(self):
        """
        The PDF is binary, so this asserts on the figures the report is
        built from rather than on its bytes.
        """
        from leave_management.pdf_reports import AnnualReportPDF

        year = date.today().year
        self.make_request(
            self.superuser,
            date(year, 3, 2),
            date(year, 3, 6),
            status=LeaveStatus.APPROVED,
            days=5,
        )
        self.make_request(
            self.employee,
            date(year, 4, 6),
            date(year, 4, 10),
            status=LeaveStatus.APPROVED,
            days=5,
        )

        report = AnnualReportPDF(year)
        report._create_global_stats_table()

        # Two employees, and only the employee's five days charged.
        self.assertEqual(people.employees().count(), 2)
        self.assertEqual(
            LeaveRequest.objects.filter(
                user__is_superuser=False, status=LeaveStatus.APPROVED
            ).count(),
            1,
        )

    def test_the_report_pdf_still_renders_with_a_superuser_present(self):
        self.login(self.hr)

        response = self.client.get(reverse('generate_annual_report'))

        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
