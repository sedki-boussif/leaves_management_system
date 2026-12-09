"""
Configuration guards: the URLs the users have bookmarked must keep
working, and the security settings must stay in place.
"""

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse


class UrlLayoutTests(SimpleTestCase):
    """Everything stays under /etoile-formation-conge/."""

    EXPECTED = {
        'dashboard': '/etoile-formation-conge/',
        'employee_dashboard': '/etoile-formation-conge/employee/',
        'hr_dashboard': '/etoile-formation-conge/hr/',
        'ceo_dashboard': '/etoile-formation-conge/ceo/',
        'submit_leave_request': '/etoile-formation-conge/submit-request/',
        'manage_holidays': '/etoile-formation-conge/holidays/',
        'manage_users': '/etoile-formation-conge/users/',
        'add_user': '/etoile-formation-conge/users/add/',
        'reports_page': '/etoile-formation-conge/reports/',
        'generate_annual_report': '/etoile-formation-conge/reports/annual/',
        'login': '/etoile-formation-conge/login/',
        'logout': '/etoile-formation-conge/logout/',
    }

    def test_url_paths_are_unchanged(self):
        for name, path in self.EXPECTED.items():
            with self.subTest(name=name):
                self.assertEqual(reverse(name), path)

    def test_parameterised_urls_are_unchanged(self):
        self.assertEqual(
            reverse('hr_review_request', args=[7]),
            '/etoile-formation-conge/hr/review/7/',
        )
        self.assertEqual(
            reverse('ceo_review_request', args=[7]),
            '/etoile-formation-conge/ceo/review/7/',
        )
        self.assertEqual(
            reverse('cancel_leave_request', args=[7]),
            '/etoile-formation-conge/cancel/7/',
        )
        self.assertEqual(
            reverse('edit_user', args=[7]),
            '/etoile-formation-conge/users/edit/7/',
        )
        self.assertEqual(
            reverse('delete_user', args=[7]),
            '/etoile-formation-conge/users/delete/7/',
        )
        self.assertEqual(
            reverse('adjust_balance', args=[7]),
            '/etoile-formation-conge/adjust-balance/7/',
        )
        self.assertEqual(
            reverse('adjust_entitlement', args=[7]),
            '/etoile-formation-conge/adjust-entitlement/7/',
        )
        self.assertEqual(
            reverse('delete_holiday', args=[7]),
            '/etoile-formation-conge/holidays/delete/7/',
        )

    def test_the_admin_url_default_is_the_historical_path(self):
        self.assertEqual(settings.ADMIN_URL, 'etoile-formation-conge/admin/')
        self.assertEqual(
            reverse('admin:index'), '/etoile-formation-conge/admin/'
        )

    def test_login_urls_point_inside_the_site_prefix(self):
        for value in (
            settings.LOGIN_URL,
            settings.LOGIN_REDIRECT_URL,
            settings.LOGOUT_REDIRECT_URL,
        ):
            self.assertTrue(
                value.startswith('/etoile-formation-conge/'), value
            )


class SecuritySettingsTests(SimpleTestCase):
    """Settings that apply in every environment."""

    def test_the_secret_key_is_read_once_and_is_not_empty(self):
        self.assertTrue(settings.SECRET_KEY)
        self.assertNotIn('SECRET_KEY', str(settings.SECRET_KEY))

    def test_proxy_ssl_header_matches_the_nginx_configuration(self):
        self.assertEqual(
            settings.SECURE_PROXY_SSL_HEADER,
            ('HTTP_X_FORWARDED_PROTO', 'https'),
        )

    def test_clickjacking_and_sniffing_protections_are_on(self):
        self.assertEqual(settings.X_FRAME_OPTIONS, 'DENY')
        self.assertTrue(settings.SECURE_CONTENT_TYPE_NOSNIFF)
        self.assertEqual(settings.SECURE_REFERRER_POLICY, 'same-origin')

    def test_sessions_last_eight_hours_and_end_with_the_browser(self):
        self.assertEqual(settings.SESSION_COOKIE_AGE, 8 * 60 * 60)
        self.assertTrue(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)

    def test_a_security_logger_is_configured(self):
        self.assertIn('security', settings.LOGGING['loggers'])
        self.assertIn('leave_management', settings.LOGGING['loggers'])
        self.assertEqual(
            settings.LOGGING['loggers']['security']['level'], 'INFO'
        )

    def test_the_language_stays_french(self):
        self.assertEqual(settings.LANGUAGE_CODE, 'fr-fr')
        self.assertEqual(settings.TIME_ZONE, 'Africa/Tunis')


class ProductionSettingsTests(SimpleTestCase):
    """
    The hardening block is guarded by PRODUCTION_HARDENING, which records
    whether the settings module was imported with DEBUG off. These
    assertions describe what the server must end up with; they are
    skipped on a developer machine running with DEBUG=True.
    """

    def test_production_hardening_is_complete(self):
        if not settings.PRODUCTION_HARDENING:
            self.skipTest("DEBUG=True : bloc production non appliqué")

        self.assertTrue(settings.SECURE_SSL_REDIRECT)
        self.assertTrue(settings.SESSION_COOKIE_SECURE)
        self.assertTrue(settings.CSRF_COOKIE_SECURE)
        self.assertGreaterEqual(settings.SECURE_HSTS_SECONDS, 3600)

    def test_hardening_is_off_in_development(self):
        if settings.PRODUCTION_HARDENING:
            self.skipTest("DEBUG=False : configuration de production")
        # Local development over plain HTTP must not be redirected.
        self.assertFalse(getattr(settings, 'SECURE_SSL_REDIRECT', False))
