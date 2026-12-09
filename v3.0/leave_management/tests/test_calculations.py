"""Tests for calculate_leave_days — the heart of every balance figure."""

from datetime import date, timedelta

from django.test import TestCase

from leave_management.models import Holiday
from leave_management.services.balance import calculate_leave_days


class CalculateLeaveDaysTests(TestCase):
    """
    The company works Monday to Saturday: only Sundays are off. Public
    holidays recorded in the Holiday table are excluded as well.
    """

    def test_single_working_day(self):
        monday = date(2026, 3, 2)
        self.assertEqual(monday.weekday(), 0)
        self.assertEqual(calculate_leave_days(monday, monday), 1)

    def test_saturday_counts_as_a_working_day(self):
        saturday = date(2026, 3, 7)
        self.assertEqual(saturday.weekday(), 5)
        self.assertEqual(calculate_leave_days(saturday, saturday), 1)

    def test_sunday_is_excluded(self):
        sunday = date(2026, 3, 8)
        self.assertEqual(sunday.weekday(), 6)
        self.assertEqual(calculate_leave_days(sunday, sunday), 0)

    def test_full_week_monday_to_sunday_counts_six_days(self):
        monday = date(2026, 3, 2)
        sunday = date(2026, 3, 8)
        self.assertEqual(calculate_leave_days(monday, sunday), 6)

    def test_two_weeks_count_twelve_days(self):
        monday = date(2026, 3, 2)
        second_sunday = date(2026, 3, 15)
        self.assertEqual(calculate_leave_days(monday, second_sunday), 12)

    def test_holiday_is_excluded(self):
        monday = date(2026, 3, 2)
        friday = date(2026, 3, 6)
        self.assertEqual(calculate_leave_days(monday, friday), 5)

        Holiday.objects.create(
            date=date(2026, 3, 4), description="Fête de test"
        )
        self.assertEqual(calculate_leave_days(monday, friday), 4)

    def test_holiday_falling_on_a_sunday_is_not_counted_twice(self):
        monday = date(2026, 3, 2)
        sunday = date(2026, 3, 8)
        Holiday.objects.create(date=sunday, description="Férié un dimanche")
        self.assertEqual(calculate_leave_days(monday, sunday), 6)

    def test_holiday_outside_the_range_is_ignored(self):
        monday = date(2026, 3, 2)
        friday = date(2026, 3, 6)
        Holiday.objects.create(
            date=date(2026, 4, 1), description="Hors période"
        )
        self.assertEqual(calculate_leave_days(monday, friday), 5)

    def test_end_before_start_returns_zero(self):
        self.assertEqual(
            calculate_leave_days(date(2026, 3, 6), date(2026, 3, 2)), 0
        )

    def test_range_made_only_of_sundays_and_holidays_returns_zero(self):
        sunday = date(2026, 3, 8)
        monday = date(2026, 3, 9)
        Holiday.objects.create(date=monday, description="Férié")
        self.assertEqual(calculate_leave_days(sunday, monday), 0)

    def test_year_boundary_is_counted_as_one_continuous_range(self):
        """28/12/2026 (Monday) to 05/01/2027 (Tuesday): 8 days, one Sunday."""
        start = date(2026, 12, 28)
        end = date(2027, 1, 5)
        self.assertEqual(start.weekday(), 0)
        total = (end - start).days + 1
        self.assertEqual(total, 9)
        self.assertEqual(calculate_leave_days(start, end), 8)

    def test_long_range_matches_a_manual_count(self):
        start = date(2026, 6, 1)
        end = date(2026, 6, 30)
        expected = sum(
            1
            for offset in range((end - start).days + 1)
            if (start + timedelta(days=offset)).weekday() != 6
        )
        self.assertEqual(calculate_leave_days(start, end), expected)
