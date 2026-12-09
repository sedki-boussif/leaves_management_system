"""
The French date, duration and day-count filters.

These are pinned tightly because they are what every list and card in the
application reads. A silent change here — a missing full stop, a wrong
plural, a year that stops appearing — is the kind of thing nobody notices
until a user does.
"""

from datetime import UTC, date, datetime, timedelta

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from leave_management.templatetags import formats


class ShortDateTests(SimpleTestCase):
    def test_weekday_day_and_month(self):
        # 15 December 2026 is a Tuesday.
        self.assertEqual(
            formats.short_date(date(2026, 12, 15)), 'mar. 15 déc.'
        )

    def test_a_monday_reads_lun(self):
        self.assertEqual(
            formats.short_date(date(2026, 12, 14)), 'lun. 14 déc.'
        )

    def test_a_sunday_reads_dim(self):
        self.assertEqual(
            formats.short_date(date(2026, 12, 20)), 'dim. 20 déc.'
        )

    def test_every_weekday_abbreviation(self):
        # 14 to 20 December 2026 is a full Monday-to-Sunday week.
        expected = ['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.']
        for offset, abbreviation in enumerate(expected):
            with self.subTest(abbreviation=abbreviation):
                moment = date(2026, 12, 14) + timedelta(days=offset)
                self.assertTrue(
                    formats.short_date(moment).startswith(abbreviation)
                )

    def test_every_month_abbreviation(self):
        expected = [
            'janv.',
            'févr.',
            'mars',
            'avr.',
            'mai',
            'juin',
            'juil.',
            'août',
            'sept.',
            'oct.',
            'nov.',
            'déc.',
        ]
        for month, abbreviation in enumerate(expected, start=1):
            with self.subTest(month=month):
                self.assertTrue(
                    formats.short_date(date(2026, month, 1)).endswith(
                        abbreviation
                    )
                )

    def test_a_datetime_is_accepted(self):
        moment = timezone.make_aware(datetime(2026, 12, 15, 9, 30))
        self.assertEqual(formats.short_date(moment), 'mar. 15 déc.')

    def test_none_is_empty(self):
        self.assertEqual(formats.short_date(None), '')

    def test_junk_is_empty(self):
        self.assertEqual(formats.short_date('pas une date'), '')

    def test_with_year(self):
        self.assertEqual(
            formats.short_date_year(date(2027, 1, 5)), 'mar. 5 janv. 2027'
        )

    def test_long_date_for_a_subtitle(self):
        self.assertEqual(
            formats.long_date(date(2026, 12, 9)), 'mercredi 9 décembre 2026'
        )

    def test_form_date_is_day_month_year(self):
        self.assertEqual(formats.form_date(date(2026, 12, 5)), '05/12/2026')


class DateRangeTests(SimpleTestCase):
    """
    The year appears only when it is not the current one, so these tests
    pin "today" rather than depending on when the suite runs.
    """

    def range_as_of(self, start, end, today):
        from unittest.mock import patch

        with patch.object(formats.timezone, 'localdate', return_value=today):
            return formats.date_range(start, end)

    def test_same_month_names_it_once(self):
        self.assertEqual(
            self.range_as_of(
                date(2026, 12, 14), date(2026, 12, 19), date(2026, 12, 9)
            ),
            'lun. 14 → sam. 19 déc.',
        )

    def test_across_two_months_names_both(self):
        self.assertEqual(
            self.range_as_of(
                date(2026, 11, 30), date(2026, 12, 4), date(2026, 12, 9)
            ),
            'lun. 30 nov. → ven. 4 déc.',
        )

    def test_a_single_day_is_just_that_day(self):
        self.assertEqual(
            self.range_as_of(
                date(2026, 12, 15), date(2026, 12, 15), date(2026, 12, 9)
            ),
            'mar. 15 déc.',
        )

    def test_a_future_year_shows_the_year(self):
        # Same month, so it is still named once; the year is what is added.
        self.assertEqual(
            self.range_as_of(
                date(2027, 3, 1), date(2027, 3, 5), date(2026, 12, 9)
            ),
            'lun. 1 → ven. 5 mars 2027',
        )

    def test_a_future_year_across_two_months_names_both(self):
        self.assertEqual(
            self.range_as_of(
                date(2027, 2, 25), date(2027, 3, 3), date(2026, 12, 9)
            ),
            'jeu. 25 févr. → mer. 3 mars 2027',
        )

    def test_a_range_crossing_new_year_shows_both_years(self):
        self.assertEqual(
            self.range_as_of(
                date(2026, 12, 28), date(2027, 1, 5), date(2026, 12, 9)
            ),
            'lun. 28 déc. 2026 → mar. 5 janv. 2027',
        )

    def test_the_current_year_is_left_out(self):
        rendered = self.range_as_of(
            date(2026, 6, 1), date(2026, 6, 5), date(2026, 12, 9)
        )
        self.assertNotIn('2026', rendered)

    def test_a_single_day_next_year_shows_the_year(self):
        self.assertEqual(
            self.range_as_of(
                date(2027, 1, 5), date(2027, 1, 5), date(2026, 12, 9)
            ),
            'mar. 5 janv. 2027',
        )

    def test_a_missing_end_falls_back_to_the_start(self):
        self.assertEqual(
            self.range_as_of(date(2026, 12, 15), None, date(2026, 12, 9)),
            'mar. 15 déc.',
        )

    def test_both_missing_is_empty(self):
        self.assertEqual(self.range_as_of(None, None, date(2026, 12, 9)), '')


class WaitingTimeTests(SimpleTestCase):
    def test_under_an_hour_reads_a_l_instant(self):
        moment = timezone.now() - timedelta(minutes=20)
        self.assertEqual(formats.waiting_since(moment), "à l'instant")

    def test_hours(self):
        moment = timezone.now() - timedelta(hours=5)
        self.assertEqual(formats.waiting_since(moment), 'depuis 5 h')

    def test_one_day_is_singular(self):
        moment = timezone.now() - timedelta(days=1, hours=2)
        self.assertEqual(formats.waiting_since(moment), 'depuis 1 jour')

    def test_several_days_are_plural(self):
        moment = timezone.now() - timedelta(days=3)
        self.assertEqual(formats.waiting_since(moment), 'depuis 3 jours')

    def test_just_under_a_day_still_reads_in_hours(self):
        moment = timezone.now() - timedelta(hours=23)
        self.assertEqual(formats.waiting_since(moment), 'depuis 23 h')

    def test_a_future_date_does_not_read_negative(self):
        moment = timezone.now() + timedelta(hours=3)
        self.assertEqual(formats.waiting_since(moment), "à l'instant")

    def test_none_is_empty(self):
        self.assertEqual(formats.waiting_since(None), '')

    def test_not_late_before_48_hours(self):
        self.assertFalse(
            formats.waiting_is_late(timezone.now() - timedelta(hours=47))
        )

    def test_late_at_48_hours(self):
        self.assertTrue(
            formats.waiting_is_late(timezone.now() - timedelta(hours=48))
        )

    def test_late_well_past_48_hours(self):
        self.assertTrue(
            formats.waiting_is_late(timezone.now() - timedelta(days=5))
        )

    def test_the_threshold_is_the_brief_s_48_hours(self):
        self.assertEqual(formats.WAITING_ALERT_HOURS, 48)

    def test_none_is_not_late(self):
        self.assertFalse(formats.waiting_is_late(None))


class DayCountTests(SimpleTestCase):
    def test_working_days_plural(self):
        self.assertEqual(formats.working_days(5), '5 j ouvrables')

    def test_working_days_singular(self):
        self.assertEqual(formats.working_days(1), '1 j ouvrable')

    def test_working_days_zero_is_plural(self):
        self.assertEqual(formats.working_days(0), '0 j ouvrable')

    def test_short_days(self):
        self.assertEqual(formats.days(13), '13 j')

    def test_short_days_handles_a_negative_balance(self):
        self.assertEqual(formats.days(-2), '-2 j')

    def test_full_days_plural(self):
        self.assertEqual(formats.full_days(18), '18 jours')

    def test_full_days_singular(self):
        self.assertEqual(formats.full_days(1), '1 jour')

    def test_none_is_empty(self):
        self.assertEqual(formats.working_days(None), '')
        self.assertEqual(formats.days(None), '')
        self.assertEqual(formats.full_days(None), '')

    def test_junk_is_empty(self):
        self.assertEqual(formats.working_days('x'), '')


class InitialsTests(SimpleTestCase):
    class FakeUser:
        def __init__(self, first='', last='', username=''):
            self.first_name = first
            self.last_name = last
            self.username = username

    def test_first_and_last(self):
        self.assertEqual(
            formats.initials(self.FakeUser('Sami', 'Trabelsi')), 'ST'
        )

    def test_only_a_first_name(self):
        self.assertEqual(formats.initials(self.FakeUser('Sami', '')), 'S')

    def test_falls_back_to_the_username(self):
        self.assertEqual(
            formats.initials(self.FakeUser('', '', 'rh_admin')), 'RH'
        )

    def test_none_is_a_question_mark(self):
        self.assertEqual(formats.initials(None), '?')

    def test_nothing_at_all_is_a_question_mark(self):
        self.assertEqual(formats.initials(self.FakeUser()), '?')


class DaysUntilTests(SimpleTestCase):
    def until(self, value, today):
        from unittest.mock import patch

        with patch.object(formats.timezone, 'localdate', return_value=today):
            return formats.days_until(value)

    def test_today(self):
        self.assertEqual(
            self.until(date(2026, 12, 9), date(2026, 12, 9)), "aujourd'hui"
        )

    def test_tomorrow(self):
        self.assertEqual(
            self.until(date(2026, 12, 10), date(2026, 12, 9)), 'demain'
        )

    def test_further_off(self):
        self.assertEqual(
            self.until(date(2026, 12, 28), date(2026, 12, 9)), 'dans 19 jours'
        )

    def test_across_the_year_boundary(self):
        self.assertEqual(
            self.until(date(2027, 1, 5), date(2026, 12, 28)), 'dans 8 jours'
        )

    def test_the_past_is_empty(self):
        self.assertEqual(self.until(date(2026, 12, 1), date(2026, 12, 9)), '')


@override_settings(TIME_ZONE='Africa/Tunis', USE_TZ=True)
class LocalDateTests(SimpleTestCase):
    """
    The filters must read the company's calendar, not the server's. At
    23:30 UTC on 31 December it is already 1 January in Tunis.
    """

    def test_a_late_utc_datetime_is_the_next_local_day(self):

        late = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)

        self.assertEqual(formats.short_date(late), 'ven. 1 janv.')
        self.assertEqual(formats.form_date(late), '01/01/2027')
