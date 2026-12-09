"""
Access-control matrix: every URL in leave_management/urls.py against
every kind of account.

The expected values describe the behaviour of the code as it is. A
superuser passes every role-restricted view: `createsuperuser` leaves the
account with the default role EMPLOYEE, and before role_required() that
meant the administrator was bounced between `dashboard` and
`hr_dashboard` for ever.
"""

from datetime import timedelta

from django.urls import reverse

from .base import LeaveTestCase, next_monday

#: Shorthand for the five actors.
ANON = 'anonymous'
EMPLOYEE = 'employee'
HR = 'hr'
CEO = 'ceo'
SUPER = 'superuser'

ACTORS = [ANON, EMPLOYEE, HR, CEO, SUPER]

LOGIN_URL = '/etoile-formation-conge/login/'


class PermissionMatrixTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        start = next_monday()
        self.pending = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )
        later = next_monday(weeks=4)
        self.hr_approved = self.make_request(
            self.employee,
            later,
            later + timedelta(days=4),
            status='HR_APPROVED',
            hr_reviewed_by=self.hr,
        )
        self.holiday = self.make_holiday(next_monday(weeks=8))

    # -- the matrix ------------------------------------------------------

    def matrix(self):
        """
        Each entry: (url, method, {actor: expected status code}).

        302 for a logged-in user means "refused, bounced to a dashboard";
        302 for the anonymous actor always means "bounced to the login
        page", which is checked separately below.
        """
        emp_id = self.other_employee.id
        return [
            # Dashboards — `dashboard` only routes, so it always redirects.
            (
                reverse('dashboard'),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 302, CEO: 302, SUPER: 302},
            ),
            (
                reverse('employee_dashboard'),
                'get',
                {ANON: 302, EMPLOYEE: 200, HR: 200, CEO: 200, SUPER: 200},
            ),
            (
                reverse('hr_dashboard'),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 302, SUPER: 200},
            ),
            (
                reverse('ceo_dashboard'),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 302, CEO: 200, SUPER: 200},
            ),
            # Leave requests — anyone signed in may submit for themselves.
            (
                reverse('submit_leave_request'),
                'get',
                {ANON: 302, EMPLOYEE: 200, HR: 200, CEO: 200, SUPER: 200},
            ),
            # Review screens.
            (
                reverse('hr_review_request', args=[self.pending.id]),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 302, SUPER: 200},
            ),
            (
                reverse('ceo_review_request', args=[self.hr_approved.id]),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 302, CEO: 200, SUPER: 200},
            ),
            # Holidays — HR and CEO both manage them.
            (
                reverse('manage_holidays'),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 200, SUPER: 200},
            ),
            (
                reverse('delete_holiday', args=[self.holiday.id]),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 405, CEO: 405, SUPER: 405},
            ),
            # Users.
            (
                reverse('manage_users'),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 200, SUPER: 200},
            ),
            (
                reverse('add_user'),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 200, SUPER: 200},
            ),
            (
                reverse('edit_user', args=[emp_id]),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 200, SUPER: 200},
            ),
            (
                reverse('delete_user', args=[emp_id]),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 405, CEO: 405, SUPER: 405},
            ),
            # Balances.
            (
                reverse('adjust_entitlement', args=[emp_id]),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 200, SUPER: 200},
            ),
            (
                reverse('adjust_balance', args=[emp_id]),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 302, SUPER: 200},
            ),
            # Reports.
            (
                reverse('reports_page'),
                'get',
                {ANON: 302, EMPLOYEE: 302, HR: 200, CEO: 200, SUPER: 200},
            ),
        ]

    def test_every_view_against_every_role(self):
        for url, method, expectations in self.matrix():
            for actor in ACTORS:
                with self.subTest(url=url, actor=actor):
                    self.client.logout()
                    if actor != ANON:
                        self.login(self.actor(actor))
                    response = getattr(self.client, method)(url)
                    self.assertEqual(
                        response.status_code,
                        expectations[actor],
                        f"{actor} {method.upper()} {url}",
                    )

    def test_anonymous_is_always_sent_to_the_login_page(self):
        for url, method, _ in self.matrix():
            with self.subTest(url=url):
                self.client.logout()
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    response.url.startswith(LOGIN_URL),
                    f"{url} redirige vers {response.url}",
                )

    def test_a_refused_employee_is_sent_to_the_dashboard(self):
        self.login(self.employee)
        for name in (
            'hr_dashboard',
            'ceo_dashboard',
            'manage_holidays',
            'manage_users',
            'add_user',
            'reports_page',
        ):
            with self.subTest(view=name):
                response = self.client.get(reverse(name))
                self.assertRedirects(
                    response, reverse('dashboard'), target_status_code=302
                )

    # -- role routing ----------------------------------------------------

    def test_dashboard_routes_each_role_to_its_own_screen(self):
        cases = {
            EMPLOYEE: 'employee_dashboard',
            HR: 'hr_dashboard',
            CEO: 'ceo_dashboard',
        }
        for actor, target in cases.items():
            with self.subTest(actor=actor):
                self.client.logout()
                self.login(self.actor(actor))
                response = self.client.get(reverse('dashboard'))
                self.assertRedirects(
                    response, reverse(target), target_status_code=200
                )

    def test_superuser_is_routed_to_the_hr_dashboard(self):
        self.login(self.superuser)
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.url, reverse('hr_dashboard'))

    # -- PDF report ------------------------------------------------------

    def test_annual_report_is_refused_to_an_employee(self):
        self.login(self.employee)
        response = self.client.get(reverse('generate_annual_report'))
        self.assertRedirects(
            response, reverse('dashboard'), target_status_code=302
        )

    def test_annual_report_is_served_to_hr(self):
        self.login(self.hr)
        response = self.client.get(reverse('generate_annual_report'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('inline', response['Content-Disposition'])

    # -- helpers ---------------------------------------------------------

    def actor(self, name):
        return {
            EMPLOYEE: self.employee,
            HR: self.hr,
            CEO: self.ceo,
            SUPER: self.superuser,
        }[name]


class SuperuserProtectionTests(LeaveTestCase):
    """The superuser account may not be edited or deleted from the app UI."""

    def test_hr_cannot_edit_the_superuser(self):
        self.login(self.hr)
        response = self.client.get(
            reverse('edit_user', args=[self.superuser.id])
        )
        self.assertRedirects(response, reverse('manage_users'))

    def test_hr_cannot_delete_the_superuser(self):
        self.login(self.hr)
        response = self.client.post(
            reverse('delete_user', args=[self.superuser.id])
        )
        self.assertRedirects(response, reverse('manage_users'))
        self.assertTrue(
            type(self.superuser).objects.filter(pk=self.superuser.pk).exists()
        )

    def test_the_superuser_is_hidden_from_the_user_list(self):
        self.login(self.hr)
        response = self.client.get(reverse('manage_users'))
        usernames = [u.username for u in response.context['users']]
        self.assertNotIn('admin', usernames)
        self.assertIn('employe', usernames)

    def test_nobody_can_delete_their_own_account(self):
        self.login(self.hr)
        response = self.client.post(reverse('delete_user', args=[self.hr.id]))
        self.assertRedirects(response, reverse('manage_users'))
        self.assertTrue(type(self.hr).objects.filter(pk=self.hr.pk).exists())
