"""
Everything that matters for an after-the-fact investigation must reach
the `security` logger: who signed in, who was locked out, and who
changed whose account, role or balance.
"""

from django.urls import reverse

from .base import PASSWORD, LeaveTestCase


class SecurityLogAssertions:
    """Find one line in a captured `security` log by its marker word."""

    def find(self, captured, marker):
        for line in captured.output:
            if marker in line:
                return line
        raise AssertionError(f"{marker} absent du journal : {captured.output}")


class AuthenticationLoggingTests(SecurityLogAssertions, LeaveTestCase):
    def setUp(self):
        super().setUp()
        from axes.utils import reset

        reset()
        self.addCleanup(reset)

    def test_a_successful_login_is_logged_with_the_role_and_the_ip(self):
        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('login'),
                {'username': self.hr.username, 'password': PASSWORD},
                HTTP_X_REAL_IP='197.0.0.21',
            )

        line = self.find(captured, 'LOGIN_SUCCESS')
        self.assertIn('user=rh', line)
        self.assertIn('role=HR', line)
        self.assertIn('ip=197.0.0.21', line)

    def test_a_failed_login_is_logged_without_the_password(self):
        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('login'),
                {'username': self.hr.username, 'password': 'tres-secret-rate'},
                HTTP_X_REAL_IP='197.0.0.22',
            )

        line = self.find(captured, 'LOGIN_FAILED')
        self.assertIn('user=rh', line)
        self.assertIn('ip=197.0.0.22', line)
        self.assertNotIn('tres-secret-rate', '\n'.join(captured.output))

    def test_a_lockout_is_logged(self):
        with self.assertLogs('security', level='INFO') as captured:
            for _ in range(5):
                self.client.post(
                    reverse('login'),
                    {'username': self.employee.username, 'password': 'faux'},
                    HTTP_X_REAL_IP='197.0.0.23',
                )

        line = self.find(captured, 'LOCKOUT')
        self.assertIn('user=employe', line)
        self.assertIn('ip=197.0.0.23', line)

    def test_a_logout_is_logged(self):
        self.login(self.employee)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(reverse('logout'))

        self.assertIn('user=employe', self.find(captured, 'LOGOUT'))

    def test_a_forwarded_for_header_is_never_logged_as_the_address(self):
        """
        X-Forwarded-For is attacker-influenced. Recording an address the
        visitor chose would make the log actively misleading, so the
        logged address comes from X-Real-IP or REMOTE_ADDR only — the
        same precedence the lockout uses.
        """
        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('login'),
                {'username': self.hr.username, 'password': PASSWORD},
                HTTP_X_FORWARDED_FOR='10.0.0.1, 192.168.1.1, 203.0.113.9',
            )

        line = self.find(captured, 'LOGIN_SUCCESS')
        self.assertNotIn('203.0.113.9', line)
        self.assertNotIn('10.0.0.1', line)
        self.assertIn('ip=127.0.0.1', line)  # REMOTE_ADDR, the real peer

    def test_the_real_ip_header_is_logged_when_nginx_sets_it(self):
        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('login'),
                {'username': self.hr.username, 'password': PASSWORD},
                HTTP_X_REAL_IP='197.0.0.24',
            )

        self.assertIn('ip=197.0.0.24', self.find(captured, 'LOGIN_SUCCESS'))


class AccountChangeLoggingTests(SecurityLogAssertions, LeaveTestCase):
    def edit_payload(self, user, **overrides):
        data = {
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'role': user.role,
            'leave_entitlement': user.leave_entitlement,
        }
        data.update(overrides)
        return data

    def test_creating_an_account_is_logged(self):
        self.login(self.hr)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('add_user'),
                {
                    'username': 'nouveau',
                    'email': 'nouveau@example.com',
                    'first_name': 'N',
                    'last_name': 'C',
                    'role': 'EMPLOYEE',
                    'leave_entitlement': 24,
                    'password1': 'Vraiment-Solide-2026',
                    'password2': 'Vraiment-Solide-2026',
                },
            )

        line = self.find(captured, 'USER_CREATED')
        self.assertIn('actor=rh', line)
        self.assertIn('target=nouveau', line)
        self.assertIn('role=EMPLOYEE', line)
        self.assertIn('entitlement=24', line)

    def test_editing_an_account_logs_the_old_and_new_values(self):
        self.login(self.hr)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('edit_user', args=[self.other_employee.id]),
                self.edit_payload(
                    self.other_employee,
                    email='change@example.com',
                    leave_entitlement=26,
                ),
            )

        line = self.find(captured, 'USER_UPDATED')
        self.assertIn('actor=rh', line)
        self.assertIn('target=employe2', line)
        self.assertIn('employe2@example.com -> change@example.com', line)
        self.assertIn('leave_entitlement: 30 -> 26', line)

    def test_an_edit_that_changes_nothing_is_not_logged(self):
        self.login(self.hr)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('edit_user', args=[self.other_employee.id]),
                self.edit_payload(self.other_employee),
            )
            # assertLogs fails on an empty log, so emit a marker.
            import logging

            logging.getLogger('security').info('MARKER')

        self.assertFalse(
            any('USER_UPDATED' in line for line in captured.output),
            captured.output,
        )

    def test_a_role_change_is_logged_on_its_own_line(self):
        self.login(self.superuser)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('edit_user', args=[self.other_employee.id]),
                self.edit_payload(self.other_employee, role='HR'),
            )

        line = self.find(captured, 'ROLE_CHANGED')
        self.assertIn('actor=admin', line)
        self.assertIn('target=employe2', line)
        self.assertIn('old=EMPLOYEE', line)
        self.assertIn('new=HR', line)

    def test_deleting_an_account_is_logged(self):
        self.login(self.hr)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('delete_user', args=[self.other_employee.id])
            )

        line = self.find(captured, 'USER_DELETED')
        self.assertIn('actor=rh', line)
        self.assertIn('target=employe2', line)
        self.assertIn('role=EMPLOYEE', line)

    def test_an_entitlement_change_is_logged(self):
        self.login(self.hr)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('adjust_entitlement', args=[self.employee.id]),
                {'leave_entitlement': 18},
            )

        line = self.find(captured, 'ENTITLEMENT_CHANGED')
        self.assertIn('actor=rh', line)
        self.assertIn('target=employe', line)
        self.assertIn('old=30', line)
        self.assertIn('new=18', line)

    def test_a_balance_adjustment_is_logged_with_its_reason(self):
        self.login(self.hr)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.post(
                reverse('adjust_balance', args=[self.employee.id]),
                {
                    'mode': 'relative',
                    'delta': -3,
                    'reason': "Correction de saisie",
                },
            )

        line = self.find(captured, 'BALANCE_ADJUSTED')
        self.assertIn('actor=rh', line)
        self.assertIn('target=employe', line)
        self.assertIn('delta=-3', line)
        self.assertIn('old=30', line)
        self.assertIn('new=27', line)
        self.assertIn('Correction de saisie', line)

    def test_a_refused_access_is_logged(self):
        self.login(self.employee)

        with self.assertLogs('security', level='INFO') as captured:
            self.client.get(reverse('manage_users'))

        self.assertIn('ACCESS_DENIED', self.find(captured, 'ACCESS_DENIED'))


class AxesSignalWiringTests(LeaveTestCase):
    """
    connect_axes_signals() imports axes, which is only importable once
    axes is in INSTALLED_APPS. Calling it unconditionally from
    AppConfig.ready() meant the whole site refused to boot on any
    installation where `pip install -r requirements.txt` had not run yet.
    """

    def test_it_connects_when_axes_is_installed(self):
        from django.apps import apps

        from leave_management import signals

        self.assertTrue(apps.is_installed('axes'))
        signals.connect_axes_signals()  # idempotent, dispatch_uid

    def test_the_lockout_receiver_survives_garbage_collection(self):
        """
        Django holds signal receivers by weak reference. As a closure
        inside connect_axes_signals() the receiver was collected the
        moment that function returned, and the LOCKOUT line went missing
        from security.log — only sometimes, which is worse.
        """
        import gc

        from axes.signals import user_locked_out

        from leave_management import signals

        signals.connect_axes_signals()
        gc.collect()

        # Django returns (sync_receivers, async_receivers).
        groups = user_locked_out._live_receivers(None)
        registered = [receiver for group in groups for receiver in group]
        self.assertIn(signals.log_lockout, registered)

    def test_it_warns_instead_of_raising_when_axes_is_absent(self):
        from unittest.mock import patch

        from leave_management import signals

        with patch('django.apps.apps.is_installed', return_value=False):
            with self.assertLogs('security', level='WARNING') as captured:
                signals.connect_axes_signals()

        self.assertIn('force brute', '\n'.join(captured.output))

    def test_the_client_ip_helper_ignores_forwarded_for(self):
        """
        Same precedence as AXES_IPWARE_META_PRECEDENCE_ORDER: X-Real-IP,
        then REMOTE_ADDR. Never X-Forwarded-For, which the client can
        write.
        """
        from leave_management.signals import client_ip

        class FakeRequest:
            def __init__(self, meta):
                self.META = meta

        # A forwarded header present and trusted-looking changes nothing.
        self.assertEqual(
            client_ip(
                FakeRequest(
                    {
                        'HTTP_X_FORWARDED_FOR': '10.0.0.1, 203.0.113.5',
                        'HTTP_X_REAL_IP': '197.0.0.5',
                        'REMOTE_ADDR': '127.0.0.1',
                    }
                )
            ),
            '197.0.0.5',
        )
        self.assertEqual(
            client_ip(
                FakeRequest(
                    {
                        'HTTP_X_FORWARDED_FOR': '203.0.113.5',
                        'REMOTE_ADDR': '127.0.0.1',
                    }
                )
            ),
            '127.0.0.1',
        )
        self.assertEqual(
            client_ip(
                FakeRequest(
                    {
                        'HTTP_X_REAL_IP': '197.0.0.6',
                        'REMOTE_ADDR': '127.0.0.1',
                    }
                )
            ),
            '197.0.0.6',
        )
        self.assertEqual(
            client_ip(FakeRequest({'REMOTE_ADDR': '127.0.0.1'})),
            '127.0.0.1',
        )
        self.assertEqual(client_ip(FakeRequest({})), '-')
        self.assertEqual(client_ip(None), '-')
