"""
Brute-force protection: five failures lock the (username, IP) pair for
thirty minutes, and the employee is shown a French explanation.

How the address itself is resolved, the X-Forwarded-For spoofing
defence and the wider username tier are in test_lockout_ip.py.
"""

from datetime import timedelta

from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from .base import PASSWORD, LeaveTestCase

#: django-axes answers a locked-out attempt with 429 Too Many Requests.
LOCKED = 429


def axes_reset():
    from axes.utils import reset

    reset()


class LockoutTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        axes_reset()
        self.addCleanup(axes_reset)
        self.url = reverse('login')

    def fail_login(self, username=None, times=1, ip='197.0.0.10'):
        response = None
        for _ in range(times):
            response = self.client.post(
                self.url,
                {
                    'username': username or self.employee.username,
                    'password': 'mauvais-mot-de-passe',
                },
                HTTP_X_REAL_IP=ip,
            )
        return response

    def test_configuration_is_five_failures_and_thirty_minutes(self):
        self.assertEqual(settings.AXES_FAILURE_LIMIT, 5)
        self.assertEqual(settings.AXES_COOLOFF_TIME, timedelta(minutes=30))

    def test_the_everyday_tier_is_the_username_and_address_pair(self):
        """
        The parameters come from a callable now, so that the wider
        username tier can have its own, higher threshold. Below that
        threshold it must return the pair and nothing else — see
        tests/test_lockout_ip.py.
        """
        from django.test import RequestFactory

        from leave_management.lockout import PAIR_ONLY, lockout_parameters

        request = RequestFactory().post(
            '/',
            {'username': self.employee.username},
            HTTP_X_REAL_IP='197.0.0.10',
        )
        self.assertEqual(lockout_parameters(request), PAIR_ONLY)

    def test_four_failures_do_not_lock_the_account(self):
        response = self.fail_login(times=4)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'temporairement bloqué')

        # The right password still works, through the real login form.
        response = self.client.post(
            self.url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_REAL_IP='197.0.0.10',
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_the_fifth_failure_locks_the_account(self):
        response = self.fail_login(times=5)

        self.assertEqual(response.status_code, LOCKED)
        self.assertContains(
            response, 'Accès temporairement bloqué', status_code=LOCKED
        )
        self.assertContains(
            response,
            'Trop de tentatives de connexion échouées',
            status_code=LOCKED,
        )

    def test_the_lockout_page_states_the_duration_in_minutes(self):
        response = self.fail_login(times=5)

        self.assertContains(response, '30 minutes', status_code=LOCKED)
        self.assertNotContains(response, '0:30:00', status_code=LOCKED)

    def test_the_lockout_page_is_in_french(self):
        response = self.fail_login(times=5)

        body = response.content.decode()
        self.assertIn('Retour à la page de connexion', body)
        self.assertIn('service RH', body)

    def test_a_locked_account_is_refused_even_with_the_right_password(self):
        self.fail_login(times=5)

        response = self.client.post(
            self.url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_REAL_IP='197.0.0.10',
        )

        self.assertEqual(response.status_code, LOCKED)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_another_user_from_the_same_ip_is_not_locked(self):
        """A colleague's typos must not lock everyone in the office."""
        self.fail_login(username=self.employee.username, times=5)

        response = self.client.post(
            self.url,
            {'username': self.hr.username, 'password': PASSWORD},
            HTTP_X_REAL_IP='197.0.0.10',
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_the_same_user_from_another_ip_is_not_locked(self):
        """Locking on the pair means a stolen username cannot lock its owner."""
        self.fail_login(times=5, ip='197.0.0.10')

        response = self.client.post(
            self.url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_REAL_IP='41.2.2.2',
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_a_successful_login_clears_the_failure_count(self):
        self.fail_login(times=4)

        self.client.post(
            self.url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_REAL_IP='197.0.0.10',
        )
        self.client.logout()

        # Four more failures would be nine in total without the reset.
        response = self.fail_login(times=4)
        self.assertEqual(response.status_code, 200)

    def test_an_unknown_username_also_counts_towards_the_lockout(self):
        response = self.fail_login(username='inexistant', times=5)
        self.assertEqual(response.status_code, LOCKED)


@override_settings(AXES_ENABLED=False)
class AxesCanBeDisabledTests(LeaveTestCase):
    """AXES_ENABLED=False is the escape hatch if the lockout misbehaves."""

    def test_no_lockout_when_disabled(self):
        url = reverse('login')
        for _ in range(8):
            self.client.post(
                url,
                {'username': self.employee.username, 'password': 'faux'},
                HTTP_X_REAL_IP='197.0.0.90',
            )

        response = self.client.post(
            url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_REAL_IP='197.0.0.90',
        )
        self.assertEqual(response.status_code, 302)
