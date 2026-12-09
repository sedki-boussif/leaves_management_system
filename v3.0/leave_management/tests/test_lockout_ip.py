"""
How the client address is resolved, and the two lockout tiers.

The point of these tests is that a client cannot choose its own lockout
key. X-Forwarded-For is attacker-influenced — nginx appends to whatever
was sent — so it is not consulted at all; only X-Real-IP, which nginx
overwrites with the address it is actually talking to.
"""

from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from leave_management.lockout import (
    PAIR_AND_USERNAME,
    PAIR_ONLY,
    lockout_parameters,
)

from .base import PASSWORD, LeaveTestCase

LOCKED = 429


def axes_reset():
    from axes.utils import reset

    reset()


class ClientIpResolutionTests(LeaveTestCase):
    def test_forwarded_for_is_not_consulted_at_all(self):
        self.assertNotIn(
            'HTTP_X_FORWARDED_FOR',
            settings.AXES_IPWARE_META_PRECEDENCE_ORDER,
        )

    def test_real_ip_is_consulted_first(self):
        self.assertEqual(
            settings.AXES_IPWARE_META_PRECEDENCE_ORDER[0], 'HTTP_X_REAL_IP'
        )

    def test_remote_addr_is_the_fallback_without_a_proxy(self):
        self.assertEqual(
            settings.AXES_IPWARE_META_PRECEDENCE_ORDER[-1], 'REMOTE_ADDR'
        )

    def test_the_resolved_address_comes_from_real_ip(self):
        from axes.helpers import get_client_ip_address
        from django.test import RequestFactory

        request = RequestFactory().post(
            '/',
            HTTP_X_REAL_IP='197.0.0.9',
            HTTP_X_FORWARDED_FOR='1.2.3.4',
        )
        self.assertEqual(get_client_ip_address(request), '197.0.0.9')

    def test_a_forwarded_for_header_alone_is_ignored(self):
        """Without X-Real-IP the forwarded header must not be believed."""
        from axes.helpers import get_client_ip_address
        from django.test import RequestFactory

        request = RequestFactory().post('/', HTTP_X_FORWARDED_FOR='1.2.3.4')
        self.assertNotEqual(get_client_ip_address(request), '1.2.3.4')


class ForwardedForSpoofingTests(LeaveTestCase):
    """
    The attack: vary X-Forwarded-For on every attempt so each one looks
    like a different client and the per-address counter never fills.
    """

    def setUp(self):
        super().setUp()
        axes_reset()
        self.addCleanup(axes_reset)
        self.url = reverse('login')

    def test_five_attempts_with_a_different_fake_forwarded_for_still_lock(
        self,
    ):
        response = None
        for index in range(5):
            response = self.client.post(
                self.url,
                {'username': self.employee.username, 'password': 'faux'},
                HTTP_X_FORWARDED_FOR=f'203.0.113.{index}',
            )

        self.assertEqual(
            response.status_code,
            LOCKED,
            "un X-Forwarded-For différent à chaque essai a contourné le "
            "verrouillage",
        )
        self.assertContains(
            response, 'Accès temporairement bloqué', status_code=LOCKED
        )

    def test_the_spoofed_addresses_are_never_recorded(self):
        from axes.models import AccessAttempt

        for index in range(5):
            self.client.post(
                self.url,
                {'username': self.employee.username, 'password': 'faux'},
                HTTP_X_FORWARDED_FOR=f'203.0.113.{index}',
            )

        recorded = set(
            AccessAttempt.objects.values_list('ip_address', flat=True)
        )
        self.assertFalse(
            {str(ip) for ip in recorded}
            & {f'203.0.113.{i}' for i in range(5)},
            f"adresses falsifiées enregistrées : {recorded}",
        )

    def test_one_attempt_record_not_five(self):
        """
        All five attempts land on the same key, so there is one row with
        five failures rather than five rows with one each.
        """
        from axes.models import AccessAttempt

        for index in range(5):
            self.client.post(
                self.url,
                {'username': self.employee.username, 'password': 'faux'},
                HTTP_X_FORWARDED_FOR=f'203.0.113.{index}',
            )

        self.assertEqual(AccessAttempt.objects.count(), 1)
        self.assertEqual(AccessAttempt.objects.get().failures_since_start, 5)

    def test_a_long_fake_forwarded_chain_does_not_help_either(self):
        response = None
        for index in range(5):
            response = self.client.post(
                self.url,
                {'username': self.employee.username, 'password': 'faux'},
                HTTP_X_FORWARDED_FOR=(
                    f'10.0.0.{index}, 172.16.0.{index}, 203.0.113.{index}'
                ),
            )

        self.assertEqual(response.status_code, LOCKED)

    def test_a_spoofed_real_ip_is_overwritten_by_nginx_in_production(self):
        """
        X-Real-IP IS trusted, which is only sound because nginx sets it.
        This test documents the assumption: when the header does arrive,
        it decides the key — so gunicorn must never be reachable except
        through nginx.
        """
        for index in range(5):
            response = self.client.post(
                self.url,
                {'username': self.employee.username, 'password': 'faux'},
                HTTP_X_REAL_IP=f'203.0.113.{index}',
            )

        # Five different trusted addresses, so no pair reaches 5.
        self.assertEqual(response.status_code, 200)


@override_settings(AXES_USERNAME_FAILURE_LIMIT=20)
class UsernameTierTests(LeaveTestCase):
    """
    The second net: one username failing across many addresses. Only
    reachable with a trusted X-Real-IP that really varies, i.e. a genuine
    distributed attack.
    """

    def setUp(self):
        super().setUp()
        axes_reset()
        self.addCleanup(axes_reset)
        self.url = reverse('login')

    def fail_from(self, address, times=1, username=None):
        response = None
        for _ in range(times):
            response = self.client.post(
                self.url,
                {
                    'username': username or self.employee.username,
                    'password': 'faux',
                },
                HTTP_X_REAL_IP=address,
            )
        return response

    def test_four_attempts_from_each_of_four_addresses_do_not_lock(self):
        """16 failures, none of them reaching either threshold."""
        for index in range(4):
            response = self.fail_from(f'203.0.113.{index}', times=4)

        self.assertEqual(response.status_code, 200)

    def test_twenty_failures_across_addresses_lock_the_username(self):
        for index in range(5):
            response = self.fail_from(f'203.0.113.{index}', times=4)

        self.assertEqual(
            response.status_code,
            LOCKED,
            "20 échecs répartis sur 5 adresses n'ont pas verrouillé le compte",
        )

    def test_the_locked_username_is_refused_from_a_brand_new_address(self):
        for index in range(5):
            self.fail_from(f'203.0.113.{index}', times=4)

        response = self.client.post(
            self.url,
            {'username': self.employee.username, 'password': PASSWORD},
            HTTP_X_REAL_IP='198.51.100.77',
        )

        self.assertEqual(response.status_code, LOCKED)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_another_username_is_untouched(self):
        for index in range(5):
            self.fail_from(f'203.0.113.{index}', times=4)

        response = self.client.post(
            self.url,
            {'username': self.hr.username, 'password': PASSWORD},
            HTTP_X_REAL_IP='198.51.100.78',
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_the_pair_tier_still_fires_first_from_one_address(self):
        """Five from one address locks long before twenty are reached."""
        response = self.fail_from('203.0.113.1', times=5)
        self.assertEqual(response.status_code, LOCKED)


class LockoutParametersTests(LeaveTestCase):
    """The callable that gives the two tiers their different limits."""

    def setUp(self):
        super().setUp()
        axes_reset()
        self.addCleanup(axes_reset)

    def request_for(self, username):
        from django.test import RequestFactory

        return RequestFactory().post(
            '/', {'username': username}, HTTP_X_REAL_IP='203.0.113.1'
        )

    def record_failures(self, username, count, address='203.0.113.9'):
        from axes.models import AccessAttempt

        AccessAttempt.objects.create(
            username=username,
            ip_address=address,
            user_agent='test',
            failures_since_start=count,
        )

    def test_the_pair_alone_is_used_below_the_threshold(self):
        self.record_failures(self.employee.username, 19)

        self.assertEqual(
            lockout_parameters(self.request_for(self.employee.username)),
            PAIR_ONLY,
        )

    def test_the_username_group_is_added_at_the_threshold(self):
        self.record_failures(self.employee.username, 20)

        self.assertEqual(
            lockout_parameters(self.request_for(self.employee.username)),
            PAIR_AND_USERNAME,
        )

    def test_failures_from_several_addresses_are_added_up(self):
        for index in range(4):
            self.record_failures(
                self.employee.username, 5, address=f'203.0.113.{index}'
            )

        self.assertEqual(
            lockout_parameters(self.request_for(self.employee.username)),
            PAIR_AND_USERNAME,
        )

    def test_another_username_s_failures_do_not_count(self):
        self.record_failures('quelqu-un-dautre', 50)

        self.assertEqual(
            lockout_parameters(self.request_for(self.employee.username)),
            PAIR_ONLY,
        )

    def test_no_username_falls_back_to_the_pair(self):
        from django.test import RequestFactory

        request = RequestFactory().post('/', HTTP_X_REAL_IP='203.0.113.1')
        self.assertEqual(lockout_parameters(request), PAIR_ONLY)

    @override_settings(AXES_USERNAME_FAILURE_LIMIT=0)
    def test_the_tier_can_be_switched_off(self):
        self.record_failures(self.employee.username, 500)

        self.assertEqual(
            lockout_parameters(self.request_for(self.employee.username)),
            PAIR_ONLY,
        )

    def test_it_accepts_an_access_attempt_as_well_as_a_request(self):
        """axes also calls it while building its log lines."""
        from axes.models import AccessAttempt

        self.record_failures(self.employee.username, 25)
        attempt = AccessAttempt.objects.get()

        self.assertEqual(lockout_parameters(attempt), PAIR_AND_USERNAME)

    def test_a_failure_inside_the_callable_falls_back_to_the_pair(self):
        """
        A mistake here must weaken the second net, never stop people
        logging in.
        """
        from unittest.mock import patch

        with patch(
            'leave_management.lockout._username_of',
            side_effect=RuntimeError('boum'),
        ):
            with self.assertLogs('leave_management.lockout', level='ERROR'):
                result = lockout_parameters(
                    self.request_for(self.employee.username)
                )

        self.assertEqual(result, PAIR_ONLY)

    def test_logging_in_still_works_when_the_callable_breaks(self):
        from unittest.mock import patch

        with patch(
            'leave_management.lockout._username_of',
            side_effect=RuntimeError('boum'),
        ):
            with self.assertLogs('leave_management.lockout', level='ERROR'):
                response = self.client.post(
                    reverse('login'),
                    {'username': self.employee.username, 'password': PASSWORD},
                    HTTP_X_REAL_IP='203.0.113.1',
                )

        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)
