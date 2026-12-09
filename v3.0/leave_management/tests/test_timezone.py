"""
Dates come from timezone.localdate(), not date.today().

The VPS runs in UTC; the company works in Africa/Tunis (UTC+1). Between
23:00 and midnight UTC the two disagree by a day, so date.today() would
put a leave request, a balance year or a report in yesterday.
"""

from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.test import SimpleTestCase
from django.utils import timezone

from .base import LeaveTestCase


class LocalDateTests(SimpleTestCase):

    def test_the_project_timezone_is_tunis(self):
        self.assertEqual(settings.TIME_ZONE, 'Africa/Tunis')
        self.assertTrue(settings.USE_TZ)

    def test_localdate_and_utc_date_differ_late_in_the_evening(self):
        """
        23:30 UTC on 31 December is already 1 January in Tunis. This is
        the window where date.today() on a UTC server would charge a
        leave request to the wrong entitlement year.
        """
        late = datetime(2026, 12, 31, 23, 30, tzinfo=dt_timezone.utc)

        self.assertEqual(late.date(), datetime(2026, 12, 31).date())
        self.assertEqual(timezone.localdate(late), datetime(2027, 1, 1).date())
        self.assertNotEqual(late.date(), timezone.localdate(late))

    def test_localdate_respects_the_project_timezone(self):
        midnight_utc = datetime(2026, 6, 15, 23, 10, tzinfo=dt_timezone.utc)
        self.assertEqual(
            timezone.localdate(midnight_utc).isoformat(), '2026-06-16'
        )


class NoNaiveDatesLeftTests(SimpleTestCase):
    """
    A grep-style guard. date.today() is not wrong everywhere, but in this
    project every use was about "what year/day is it for the company",
    which is exactly what localdate answers.
    """

    #: Everything that answers "what day is it for the company".
    DIRECTORIES = [
        'leave_management/views',
        'leave_management/services',
    ]
    MODULES = [
        'leave_management/models.py',
        'leave_management/forms.py',
        'leave_management/pdf_reports.py',
        'leave_management/lockout.py',
        'leave_management/management/commands/reset_annual_leave.py',
        'leave_management/management/commands/populate_tunisia_holidays.py',
    ]

    def test_no_module_calls_date_today_or_datetime_now(self):
        from pathlib import Path

        from django.conf import settings as dj_settings

        root = Path(dj_settings.BASE_DIR)

        paths = [root / relative for relative in self.MODULES]
        for directory in self.DIRECTORIES:
            paths.extend(sorted((root / directory).glob('*.py')))

        offenders = []
        for path in paths:
            relative = path.relative_to(root)
            source = path.read_text(encoding='utf-8')
            for number, line in enumerate(source.splitlines(), start=1):
                stripped = line.strip()
                if stripped.startswith('#'):
                    continue
                if 'date.today()' in line or 'datetime.now()' in line:
                    offenders.append(f'{relative}:{number}: {stripped}')

        self.assertEqual(offenders, [], 'utiliser timezone.localdate()')


class BalanceYearUsesLocalDateTests(LeaveTestCase):
    """The year-scoped properties must agree with localdate."""

    def test_the_current_year_properties_use_the_local_year(self):
        year = timezone.localdate().year

        self.assertEqual(
            self.employee.used_days,
            self.employee.used_days_in_year(year),
        )
        self.assertEqual(
            self.employee.pending_days,
            self.employee.pending_days_in_year(year),
        )
        self.assertEqual(
            self.employee.remaining_days,
            self.employee.remaining_days_in_year(year),
        )
        self.assertEqual(
            self.employee.available_days,
            self.employee.available_days_in_year(year),
        )
        self.assertEqual(
            self.employee.balance_adjustment,
            self.employee.balance_adjustment_in_year(year),
        )
