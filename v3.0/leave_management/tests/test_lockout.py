"""
Brute-force protection: five failures lock the (username, IP) pair for
thirty minutes, and the employee is shown a French explanation.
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
                {'username': username or self.employee.username,
                 'password': 'mauvais-mot-de-passe'},
                HTTP_X_FORWARDED_FOR=ip,
            )
        return response

    def test_configuration_is_five_failures_and_thirty_minutes(self):
        self.assertEqual(settings.AXES_FAILURE_LIMIT, 5)
        self.assertEqual(settings.AXES_COOLOFF_TIME, timedelta(minutes=30))
        self.assertEqual(
            settings.AXES_LOCKOUT_PARAMETERS, [['username', 'ip_address']]
        )

    def test_four_failures_do_not_lock_the_account(self):
        response = self.fail_login(times=4)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'temporairement bloqué')

        # The right password still works, through the real login form.
        response = self.client.post(
            self.url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_FORWARDED_FOR='197.0.0.10',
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
            response, 'Trop de tentatives de connexion échouées',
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
            HTTP_X_FORWARDED_FOR='197.0.0.10',
        )

        self.assertEqual(response.status_code, LOCKED)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_another_user_from_the_same_ip_is_not_locked(self):
        """A colleague's typos must not lock everyone in the office."""
        self.fail_login(username=self.employee.username, times=5)

        response = self.client.post(
            self.url,
            {'username': self.hr.username, 'password': PASSWORD},
            HTTP_X_FORWARDED_FOR='197.0.0.10',
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_the_same_user_from_another_ip_is_not_locked(self):
        """Locking on the pair means a stolen username cannot lock its owner."""
        self.fail_login(times=5, ip='197.0.0.10')

        response = self.client.post(
            self.url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_FORWARDED_FOR='41.2.2.2',
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_a_successful_login_clears_the_failure_count(self):
        self.fail_login(times=4)

        self.client.post(
            self.url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_FORWARDED_FOR='197.0.0.10',
        )
        self.client.logout()

        # Four more failures would be nine in total without the reset.
        response = self.fail_login(times=4)
        self.assertEqual(response.status_code, 200)

    def test_an_unknown_username_also_counts_towards_the_lockout(self):
        response = self.fail_login(username='inexistant', times=5)
        self.assertEqual(response.status_code, LOCKED)


class ClientIpBehindNginxTests(LeaveTestCase):
    """
    nginx appends the real peer address to the right of X-Forwarded-For,
    so the right-most entry is the only trustworthy one.
    """

    def setUp(self):
        super().setUp()
        axes_reset()
        self.addCleanup(axes_reset)

    def test_the_right_most_forwarded_address_is_the_one_used(self):
        self.assertEqual(settings.AXES_IPWARE_PROXY_ORDER, 'right-most')
        self.assertEqual(
            settings.AXES_IPWARE_META_PRECEDENCE_ORDER[0],
            'HTTP_X_FORWARDED_FOR',
        )

    def test_a_spoofed_left_hand_address_does_not_dodge_the_lockout(self):
        """
        The attacker prepends a different address on every try. Only the
        right-most entry — the one nginx added — is counted, so the five
        attempts still land on the same key and still lock.
        """
        url = reverse('login')
        for index in range(5):
            response = self.client.post(
                url,
                {'username': self.employee.username, 'password': 'faux'},
                HTTP_X_FORWARDED_FOR=f'10.0.0.{index}, 197.0.0.55',
            )

        self.assertEqual(response.status_code, LOCKED)

    def test_real_ip_is_used_when_forwarded_for_is_absent(self):
        self.assertIn('HTTP_X_REAL_IP',
                      settings.AXES_IPWARE_META_PRECEDENCE_ORDER)

        url = reverse('login')
        for _ in range(5):
            response = self.client.post(
                url,
                {'username': self.employee.username, 'password': 'faux'},
                HTTP_X_REAL_IP='197.0.0.77',
            )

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
                HTTP_X_FORWARDED_FOR='197.0.0.90',
            )

        response = self.client.post(
            url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_FORWARDED_FOR='197.0.0.90',
        )
        self.assertEqual(response.status_code, 302)
