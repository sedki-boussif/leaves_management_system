"""
Shared helpers for the leave_management test suite.

Every view test renders templates that use {% static %}, and the project
serves static files through WhiteNoise's manifest storage. Without a
collected manifest that raises, so the base class swaps in plain static
storage for the duration of the tests. It also swaps the production
password hasher for a fast one: each test case creates five accounts and
PBKDF2 otherwise dominates the runtime.
"""

import logging
from datetime import date, timedelta

from django.test import TestCase, override_settings

from leave_management.models import Holiday, LeaveRequest, User

PLAIN_STATIC = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}

FAST_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

PASSWORD = 'Tr3s-S3cret-2026!'


def next_monday(weeks=1):
    """A Monday comfortably in the future, so form date validation passes."""
    today = date.today()
    monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
    return monday + timedelta(weeks=weeks - 1)


def same_year_monday(weeks=1):
    """
    A Monday in the spring of next year: always in the future, and always
    in the same calendar year whatever today's date is.

    next_monday() is enough for most tests, but a balance test needs two
    date ranges charged to one entitlement year. Run in December,
    next_monday(weeks=4) silently lands in January and is checked against
    the following year's fresh entitlement.
    """
    year = date.today().year + 1
    first = date(year, 1, 1)
    first += timedelta(days=(7 - first.weekday()) % 7)
    return first + timedelta(weeks=weeks + 6)


# With DEBUG=False the production block in settings turns on
# SECURE_SSL_REDIRECT, which would answer every test-client request with a
# 301 to https. Switched off so the suite also runs on the VPS.
@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
)
class LeaveTestCase(TestCase):
    """Base class with the four kinds of account the app knows about."""

    #: Loggers that would otherwise flood the test output. The security and
    #: axes loggers are asserted on explicitly where they matter, with
    #: assertLogs, which works regardless of this level.
    QUIET_LOGGERS = ('axes', 'security', 'leave_management')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name in cls.QUIET_LOGGERS:
            logger = logging.getLogger(name)
            cls.addClassCleanup(logger.setLevel, logger.level)
            logger.setLevel(logging.CRITICAL)

    def setUp(self):
        super().setUp()
        self.employee = self.make_user('employe', 'EMPLOYEE')
        self.other_employee = self.make_user('employe2', 'EMPLOYEE')
        self.hr = self.make_user('rh', 'HR')
        self.ceo = self.make_user('dg', 'CEO')
        self.superuser = User.objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password=PASSWORD,
        )

    @staticmethod
    def make_user(username, role, entitlement=30, **extra):
        return User.objects.create_user(
            username=username,
            email=f'{username}@example.com',
            password=PASSWORD,
            first_name=username.capitalize(),
            last_name='Test',
            role=role,
            leave_entitlement=entitlement,
            **extra,
        )

    def assertSubmitted(self, response):
        """
        A successful submission lands on the confirmation screen.

        Phase 4b: the POST redirects to « Demande envoyée » for the
        request it just created, rather than back to the dashboard, so a
        reload cannot resubmit and the timeline is the first thing the
        employee sees. The newest request is the one that was just made.
        """
        from django.urls import reverse

        newest = LeaveRequest.objects.order_by('-pk').first()
        self.assertIsNotNone(newest, "aucune demande n'a été créée")
        self.assertRedirects(
            response, reverse('request_submitted', args=[newest.pk])
        )

    def login(self, user):
        """
        Sign `user` in without going through the login form.

        client.login() calls authenticate() without a request, which the
        Axes backend refuses by design. Tests that care about
        authentication itself post to the login URL instead; see
        test_lockout.py.
        """
        self.client.force_login(user)

    @staticmethod
    def make_request(user, start, end, status='PENDING', days=None, **extra):
        """Create a LeaveRequest directly, bypassing the form."""
        from leave_management.services.balance import calculate_leave_days

        return LeaveRequest.objects.create(
            user=user,
            start_date=start,
            end_date=end,
            number_of_days=days
            if days is not None
            else calculate_leave_days(start, end),
            status=status,
            **extra,
        )

    @staticmethod
    def make_holiday(when, description='Jour férié de test'):
        return Holiday.objects.create(date=when, description=description)

    # -- the e-mail outbox ----------------------------------------------
    # Notifications are queued, not sent, during a request. These two
    # helpers are the difference between asserting on what was queued
    # and asserting on what actually reached the mail backend.

    @staticmethod
    def queued_emails():
        """Everything currently waiting in the outbox, oldest first."""
        from leave_management.models import EmailOutbox

        return list(EmailOutbox.objects.order_by('pk'))

    @staticmethod
    def queued_recipients():
        """Every address the queue is addressed to, flattened."""
        from leave_management.models import EmailOutbox

        return [
            address
            for row in EmailOutbox.objects.all()
            for address in row.recipients
        ]

    @staticmethod
    def drain_emails(**options):
        """Run send_queued_emails, so mail.outbox reflects the queue."""
        from django.core.management import call_command

        options.setdefault('verbosity', 0)
        call_command('send_queued_emails', **options)

    def delivered_emails(self):
        """
        Drain the queue and return what reached the mail backend.

        Use this wherever a test used to read mail.outbox directly: the
        application queues rather than sends, so the assertion has to go
        through the command that production runs on a timer. That makes
        these tests cover the whole path instead of stopping at the
        INSERT.
        """
        from django.core import mail

        self.drain_emails()
        return mail.outbox
