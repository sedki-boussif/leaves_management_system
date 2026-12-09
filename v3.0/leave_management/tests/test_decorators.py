"""The single role_required decorator that replaced the three old ones."""

from django.urls import reverse

from leave_management import views

from .base import LeaveTestCase


class RoleRequiredTests(LeaveTestCase):
    def test_the_decorator_keeps_the_view_identity(self):
        """
        functools.wraps: without it every decorated view was called
        'wrapper', which makes error pages and tracebacks useless.
        """
        for name in (
            'hr_dashboard',
            'ceo_dashboard',
            'manage_users',
            'add_user',
            'edit_user',
            'delete_user',
            'adjust_balance',
            'adjust_entitlement',
            'manage_holidays',
            'delete_holiday',
            'reports_page',
            'generate_annual_report',
            'hr_review_request',
            'ceo_review_request',
        ):
            with self.subTest(view=name):
                view = getattr(views, name)
                self.assertEqual(view.__name__, name)
                self.assertIsNotNone(view.__doc__)

    def test_the_old_decorators_are_gone(self):
        for old in ('hr_required', 'ceo_required', 'hr_or_ceo_required'):
            self.assertFalse(
                hasattr(views, old),
                f"{old} devrait avoir été remplacé par role_required",
            )

    def test_an_allowed_role_passes(self):
        self.login(self.hr)
        self.assertEqual(
            self.client.get(reverse('hr_dashboard')).status_code, 200
        )

    def test_a_refused_role_is_redirected_with_a_french_message(self):
        self.login(self.employee)

        response = self.client.get(reverse('hr_dashboard'), follow=True)

        self.assertContains(response, 'Accès réservé aux RH')

    def test_the_ceo_refusal_message_names_the_role(self):
        self.login(self.employee)

        response = self.client.get(reverse('ceo_dashboard'), follow=True)

        self.assertContains(response, 'Accès réservé au Directeur Général')

    def test_the_combined_refusal_message_names_both_roles(self):
        self.login(self.employee)

        response = self.client.get(reverse('manage_users'), follow=True)

        self.assertContains(
            response, 'Accès réservé aux RH et au Directeur Général'
        )

    def test_a_refusal_is_written_to_the_security_log(self):
        self.login(self.employee)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.get(reverse('hr_dashboard'))

        self.assertTrue(
            any(
                'ACCESS_DENIED' in line and 'employe' in line
                for line in captured.output
            ),
            captured.output,
        )

    def test_a_role_set_accepts_both_of_its_roles(self):
        for user in (self.hr, self.ceo):
            with self.subTest(role=user.role):
                self.client.logout()
                self.login(user)
                self.assertEqual(
                    self.client.get(reverse('manage_holidays')).status_code,
                    200,
                )


class SuperuserRedirectLoopTests(LeaveTestCase):
    """
    `createsuperuser` cannot set the application role, so a fresh
    superuser has role EMPLOYEE. `dashboard` sent it to `hr_dashboard`,
    which refused it and sent it back to `dashboard`: the administrator
    could not reach any page at all.
    """

    def test_a_fresh_superuser_has_the_employee_role(self):
        self.assertEqual(self.superuser.role, 'EMPLOYEE')

    def test_the_superuser_reaches_the_hr_dashboard_in_one_hop(self):
        self.login(self.superuser)

        response = self.client.get(reverse('dashboard'), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.redirect_chain, [(reverse('hr_dashboard'), 302)]
        )

    def test_the_superuser_passes_every_role_restricted_view(self):
        self.login(self.superuser)
        for name in (
            'hr_dashboard',
            'ceo_dashboard',
            'manage_users',
            'add_user',
            'manage_holidays',
            'reports_page',
        ):
            with self.subTest(view=name):
                self.assertEqual(
                    self.client.get(reverse(name)).status_code, 200
                )

    def test_the_superuser_can_adjust_a_balance(self):
        self.login(self.superuser)

        response = self.client.get(
            reverse('adjust_balance', args=[self.employee.id])
        )

        self.assertEqual(response.status_code, 200)

    def test_the_decorator_is_the_only_gate_the_superuser_needs(self):
        """No endless redirect: follow=True would hit Django's loop guard."""
        self.login(self.superuser)
        response = self.client.get(reverse('dashboard'), follow=True)
        self.assertLessEqual(len(response.redirect_chain), 2)
