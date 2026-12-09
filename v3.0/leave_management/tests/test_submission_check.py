"""
The one definition of a working day, and the one submission check.

Phase 4b needs three things to agree exactly: the calendar that shades a
day, the summary that says "5 j ouvrables · non comptés : dim. 20", and
the server that accepts or refuses the request. They agree because they
all call the functions tested here — `balance.is_working_day` and
`workflow.submission_problems` — rather than each deciding for itself.

The French messages are pinned: they are what the employee reads, in the
form errors, in the warnings under the calendar and in the refusal.
"""

from datetime import date, timedelta

from django.utils import timezone

from leave_management.models import LeaveStatus
from leave_management.services import balance, workflow

from .base import LeaveTestCase, same_year_monday


class WorkingDayTests(LeaveTestCase):
    """Monday to Saturday, minus the public holidays on file."""

    def test_sunday_is_the_only_day_off_in_an_ordinary_week(self):
        monday = date(2026, 12, 14)

        for offset, expected in enumerate(
            [True, True, True, True, True, True, False]
        ):
            day = monday + timedelta(days=offset)
            with self.subTest(day=day):
                self.assertEqual(balance.is_working_day(day), expected)

    def test_saturday_counts(self):
        self.assertTrue(balance.is_working_day(date(2026, 12, 19)))

    def test_a_holiday_does_not_count(self):
        holiday = date(2026, 12, 17)

        self.assertFalse(balance.is_working_day(holiday, {holiday}))
        self.assertTrue(balance.is_working_day(holiday, set()))

    def test_a_holiday_mapping_works_wherever_a_set_does(self):
        holiday = date(2026, 12, 17)
        names = {holiday: 'Fête de la Révolution'}

        self.assertFalse(balance.is_working_day(holiday, names))

    def test_the_reason_names_the_holiday(self):
        holiday = date(2026, 12, 17)

        self.assertEqual(
            balance.non_working_reason(
                holiday, {holiday: 'Fête de la Révolution'}
            ),
            ('holiday', 'Fête de la Révolution'),
        )

    def test_the_reason_for_a_sunday(self):
        self.assertEqual(
            balance.non_working_reason(date(2026, 12, 20)),
            ('sunday', 'Dimanche'),
        )

    def test_a_working_day_has_no_reason(self):
        self.assertIsNone(balance.non_working_reason(date(2026, 12, 15)))

    def test_a_sunday_that_is_also_a_holiday_is_reported_as_sunday(self):
        """
        It is excluded once either way, and "Dimanche" is the plainer
        explanation of the two.
        """
        sunday = date(2026, 12, 20)

        self.assertEqual(
            balance.non_working_reason(sunday, {sunday: 'Noël'})[0], 'sunday'
        )

    def test_the_day_count_uses_the_same_rule(self):
        """
        calculate_leave_days is now written in terms of is_working_day,
        so this is the check that the two cannot diverge.
        """
        start, end = date(2026, 12, 14), date(2026, 12, 20)
        holidays = {date(2026, 12, 17)}

        by_hand = sum(
            1
            for day in balance.days_in_range(start, end)
            if balance.is_working_day(day, holidays)
        )

        self.assertEqual(
            balance.calculate_leave_days(start, end, holidays), by_hand
        )
        self.assertEqual(by_hand, 5)


class ExcludedDaysTests(LeaveTestCase):
    def test_it_lists_sundays_and_holidays_in_order(self):
        self.make_holiday(date(2026, 12, 17), 'Fête de la Révolution')

        excluded = balance.excluded_days(
            date(2026, 12, 14), date(2026, 12, 21)
        )

        self.assertEqual(
            excluded,
            [
                (date(2026, 12, 17), 'holiday', 'Fête de la Révolution'),
                (date(2026, 12, 20), 'sunday', 'Dimanche'),
            ],
        )

    def test_a_full_working_week_excludes_nothing(self):
        self.assertEqual(
            balance.excluded_days(date(2026, 12, 14), date(2026, 12, 19)), []
        )

    def test_a_backwards_range_excludes_nothing(self):
        self.assertEqual(
            balance.excluded_days(date(2026, 12, 19), date(2026, 12, 14)), []
        )


class WorkingDaysByYearTests(LeaveTestCase):
    def test_a_single_year_range(self):
        self.assertEqual(
            balance.working_days_by_year(
                date(2026, 12, 14), date(2026, 12, 19)
            ),
            {2026: 6},
        )

    def test_a_range_across_31_december_splits(self):
        split = balance.working_days_by_year(
            date(2026, 12, 28), date(2027, 1, 5)
        )

        self.assertEqual(sorted(split), [2026, 2027])
        self.assertEqual(sum(split.values()), 8)  # one Sunday, 3 Jan
        self.assertEqual(split[2026], 4)  # 28, 29, 30, 31
        self.assertEqual(split[2027], 4)  # 1, 2, 4, 5

    def test_a_backwards_range_is_empty(self):
        self.assertEqual(
            balance.working_days_by_year(
                date(2026, 12, 19), date(2026, 12, 14)
            ),
            {},
        )


class SubmissionProblemsTests(LeaveTestCase):
    """
    The rules, as the form, the summary endpoint and submit() all see
    them.
    """

    def codes(self, start, end, user=None, exclude_pk=None):
        return [
            problem.code
            for problem in workflow.submission_problems(
                user or self.employee, start, end, exclude_pk=exclude_pk
            )
        ]

    def test_a_normal_request_has_no_problem(self):
        start = same_year_monday()

        self.assertEqual(self.codes(start, start + timedelta(days=4)), [])

    def test_a_single_day_has_no_problem(self):
        start = same_year_monday()

        self.assertEqual(self.codes(start, start), [])

    def test_missing_dates_are_not_this_function_s_business(self):
        self.assertEqual(
            workflow.submission_problems(self.employee, None, None), []
        )
        self.assertEqual(
            workflow.submission_problems(
                self.employee, same_year_monday(), None
            ),
            [],
        )

    def test_an_end_before_the_start_is_the_only_problem_reported(self):
        start = same_year_monday()

        problems = workflow.submission_problems(
            self.employee, start, start - timedelta(days=3)
        )

        self.assertEqual(
            [problem.code for problem in problems], [workflow.END_BEFORE_START]
        )
        self.assertEqual(
            problems[0].message,
            "La date de fin doit être égale ou postérieure à la date de début",
        )

    def test_a_past_start_is_refused(self):
        yesterday = timezone.localdate() - timedelta(days=1)

        problems = workflow.submission_problems(
            self.employee, yesterday, yesterday + timedelta(days=2)
        )

        self.assertIn(workflow.PAST, [p.code for p in problems])
        self.assertEqual(
            problems[0].message,
            "La date de début ne peut pas être dans le passé",
        )

    def test_a_range_with_no_working_day_is_refused(self):
        """A single Sunday."""
        sunday = same_year_monday() + timedelta(days=6)

        problems = workflow.submission_problems(self.employee, sunday, sunday)

        self.assertEqual([p.code for p in problems], [workflow.NO_WORKING_DAY])
        self.assertIn('aucun jour ouvrable', problems[0].message)

    def test_a_single_holiday_is_refused_for_the_same_reason(self):
        monday = same_year_monday()
        self.make_holiday(monday, 'Jour férié de test')

        self.assertEqual(self.codes(monday, monday), [workflow.NO_WORKING_DAY])

    def test_an_overlap_with_an_own_pending_request_is_refused(self):
        start = same_year_monday()
        self.make_request(self.employee, start, start + timedelta(days=4))

        problems = workflow.submission_problems(
            self.employee, start + timedelta(days=2), start + timedelta(days=6)
        )

        self.assertIn(workflow.OVERLAP, [p.code for p in problems])
        message = next(
            p.message for p in problems if p.code == workflow.OVERLAP
        )
        self.assertIn('déjà une demande sur cette période', message)
        self.assertIn('En attente RH', message)

    def test_the_overlap_message_uses_the_short_status_label(self):
        start = same_year_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.HR_APPROVED,
            hr_reviewed_by=self.hr,
        )

        problems = workflow.submission_problems(
            self.employee, start, start + timedelta(days=4)
        )

        message = next(
            p.message for p in problems if p.code == workflow.OVERLAP
        )
        self.assertIn('Chez le DG', message)

    def test_an_overlap_with_an_approved_request_is_refused(self):
        start = same_year_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.APPROVED,
        )

        self.assertIn(workflow.OVERLAP, self.codes(start, start))

    def test_a_refused_or_cancelled_request_does_not_overlap(self):
        start = same_year_monday()

        for status in (
            LeaveStatus.REJECTED_BY_HR,
            LeaveStatus.REJECTED_BY_CEO,
            LeaveStatus.CANCELLED,
        ):
            with self.subTest(status=status):
                self.employee.leave_requests.all().delete()
                self.make_request(
                    self.employee,
                    start,
                    start + timedelta(days=4),
                    status=status,
                )

                self.assertEqual(self.codes(start, start), [])

    def test_a_colleague_s_request_does_not_overlap(self):
        start = same_year_monday()
        self.make_request(
            self.other_employee, start, start + timedelta(days=4)
        )

        self.assertEqual(self.codes(start, start + timedelta(days=4)), [])

    def test_a_request_does_not_clash_with_itself(self):
        start = same_year_monday()
        own = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )

        self.assertEqual(
            self.codes(start, start + timedelta(days=4), exclude_pk=own.pk),
            [],
        )

    def test_an_insufficient_balance_is_refused_and_counts_pending_days(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=6)
        first = same_year_monday()
        self.make_request(small, first, first + timedelta(days=4))  # 5 days

        second = same_year_monday(weeks=4)
        problems = workflow.submission_problems(
            small, second, second + timedelta(days=4)
        )

        self.assertEqual(
            [p.code for p in problems], [workflow.INSUFFICIENT_BALANCE]
        )
        self.assertEqual(
            problems[0].message,
            "Solde insuffisant : vous demandez 5 jour(s) et votre solde "
            "disponible est de 1 jour(s), dont 5 jour(s) déjà en attente "
            "de validation.",
        )

    def test_exactly_the_available_balance_is_allowed(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=6)
        first = same_year_monday()
        self.make_request(small, first, first + timedelta(days=4))

        second = same_year_monday(weeks=4)

        self.assertEqual(
            workflow.submission_problems(small, second, second), []
        )

    def test_each_year_of_a_spanning_leave_is_checked_on_its_own(self):
        """
        The message names the year, because "solde insuffisant" without
        one is unanswerable when a leave straddles 31 December.
        """
        year = timezone.localdate().year + 1
        small = self.make_user('petit', 'EMPLOYEE', entitlement=2)

        problems = workflow.submission_problems(
            small, date(year, 12, 28), date(year + 1, 1, 6)
        )

        self.assertTrue(problems)
        self.assertTrue(
            all(p.code == workflow.INSUFFICIENT_BALANCE for p in problems)
        )
        self.assertIn(f'pour {year}', problems[0].message)
        self.assertIn(f'pour {year + 1}', problems[1].message)

    def test_several_problems_are_all_reported_worst_first(self):
        """
        A form raises on the first; the screen shows them all. The order
        is what makes both behave sensibly.
        """
        start = timezone.localdate() - timedelta(days=7)
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.APPROVED,
        )

        codes = self.codes(start, start + timedelta(days=4))

        self.assertEqual(codes[0], workflow.PAST)
        self.assertIn(workflow.OVERLAP, codes)

    def test_without_a_user_only_the_date_rules_run(self):
        start = same_year_monday()
        self.make_request(self.employee, start, start + timedelta(days=4))

        self.assertEqual(
            workflow.submission_problems(
                None, start, start + timedelta(days=4)
            ),
            [],
        )


class SubmitRechecksUnderTheLockTests(LeaveTestCase):
    """
    submit() calls the same function again, so a request that became
    illegal while the form was open is still refused.
    """

    def test_an_overlap_created_meanwhile_is_refused(self):
        from leave_management.models import LeaveRequest

        start = same_year_monday()
        # The employee submitted something else in another tab.
        self.make_request(self.employee, start, start + timedelta(days=4))

        with self.assertRaises(workflow.TransitionRefused) as refusal:
            workflow.submit(
                self.employee,
                LeaveRequest(
                    user=self.employee,
                    start_date=start,
                    end_date=start + timedelta(days=4),
                    number_of_days=5,
                ),
            )

        self.assertIn(
            'déjà une demande sur cette période', str(refusal.exception)
        )
        self.assertEqual(self.employee.leave_requests.count(), 1)

    def test_the_first_problem_is_the_refusal(self):
        from leave_management.models import LeaveRequest

        start = timezone.localdate() - timedelta(days=3)

        with self.assertRaises(workflow.TransitionRefused) as refusal:
            workflow.submit(
                self.employee,
                LeaveRequest(
                    user=self.employee,
                    start_date=start,
                    end_date=start + timedelta(days=2),
                    number_of_days=3,
                ),
            )

        self.assertEqual(
            str(refusal.exception),
            "La date de début ne peut pas être dans le passé",
        )


class BalancesByYearTests(LeaveTestCase):
    """
    The grouped read the request screen uses.

    It must give exactly what the per-year functions give — otherwise
    the warnings under the calendar and the refusal on submit could
    disagree, which is the one thing this phase is built to prevent.
    """

    def setUp(self):
        super().setUp()
        self.year = timezone.localdate().year

    def test_it_matches_the_per_year_functions(self):
        from leave_management.models import LeaveAdjustment

        self.make_request(
            self.employee,
            date(self.year, 3, 2),
            date(self.year, 3, 6),
            status=LeaveStatus.APPROVED,
            days=5,
        )
        self.make_request(
            self.employee,
            date(self.year, 5, 4),
            date(self.year, 5, 6),
            days=3,
        )
        LeaveAdjustment.objects.create(
            user=self.employee,
            year=self.year,
            days=2,
            reason='Report',
            created_by=self.hr,
        )

        grouped = balance.balances_by_year(self.employee, [self.year])
        one = balance.balance_summary(self.employee, self.year)

        self.assertEqual(grouped[self.year], one)

    def test_a_leave_across_31_december_is_split_between_the_years(self):
        self.make_request(
            self.employee,
            date(self.year, 12, 28),
            date(self.year + 1, 1, 5),
            status=LeaveStatus.APPROVED,
            days=8,
        )

        grouped = balance.balances_by_year(
            self.employee, [self.year, self.year + 1]
        )

        self.assertEqual(grouped[self.year]['used'], 4)
        self.assertEqual(grouped[self.year + 1]['used'], 4)
        self.assertEqual(
            grouped[self.year],
            balance.balance_summary(self.employee, self.year),
        )
        self.assertEqual(
            grouped[self.year + 1],
            balance.balance_summary(self.employee, self.year + 1),
        )

    def test_it_costs_two_queries_whatever_the_number_of_years(self):
        with self.assertNumQueries(2):
            balance.balances_by_year(self.employee, [self.year])

        with self.assertNumQueries(2):
            balance.balances_by_year(
                self.employee, range(self.year, self.year + 5)
            )

    def test_no_years_is_no_queries(self):
        with self.assertNumQueries(0):
            self.assertEqual(balance.balances_by_year(self.employee, []), {})

    def test_passing_the_figures_in_changes_no_answer(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=4)
        start = same_year_monday()
        end = start + timedelta(days=5)

        figures = balance.balances_by_year(small, [start.year])
        with_figures = workflow.submission_problems(
            small, start, end, figures=figures
        )
        without = workflow.submission_problems(small, start, end)

        self.assertEqual(
            [(p.code, p.message) for p in with_figures],
            [(p.code, p.message) for p in without],
        )
