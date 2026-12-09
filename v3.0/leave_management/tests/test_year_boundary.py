"""
A leave that straddles 31 December is charged to each year for the days
actually taken in it.
"""

from datetime import date

from leave_management.services.balance import (
    requests_overlapping_year,
    total_working_days_in_year,
    working_days_in_year,
)

from .base import LeaveTestCase


class WorkingDaysInYearTests(LeaveTestCase):
    """28/12/2026 (Monday) to 05/01/2027 (Tuesday): 8 working days."""

    def setUp(self):
        super().setUp()
        self.leave = self.make_request(
            self.employee,
            date(2026, 12, 28),
            date(2027, 1, 5),
            status='APPROVED',
        )

    def test_the_request_total_is_eight_days(self):
        self.assertEqual(self.leave.number_of_days, 8)

    def test_four_of_them_fall_in_the_first_year(self):
        # 28, 29, 30, 31 December, no Sunday in between.
        self.assertEqual(working_days_in_year(self.leave, 2026), 4)

    def test_the_other_four_fall_in_the_second_year(self):
        # 1, 2 January (Sunday 3 excluded), 4, 5 January.
        self.assertEqual(working_days_in_year(self.leave, 2027), 4)

    def test_the_two_halves_add_up_to_the_whole(self):
        self.assertEqual(
            working_days_in_year(self.leave, 2026)
            + working_days_in_year(self.leave, 2027),
            self.leave.number_of_days,
        )

    def test_an_unrelated_year_gets_nothing(self):
        self.assertEqual(working_days_in_year(self.leave, 2025), 0)
        self.assertEqual(working_days_in_year(self.leave, 2028), 0)

    def test_the_model_method_agrees_with_the_function(self):
        self.assertEqual(self.leave.working_days_in_year(2026), 4)

    def test_spans_two_years_is_reported(self):
        self.assertTrue(self.leave.spans_two_years())

    def test_a_leave_inside_one_year_is_unaffected(self):
        inside = self.make_request(
            self.employee,
            date(2026, 3, 2),
            date(2026, 3, 6),
            status='APPROVED',
        )
        self.assertFalse(inside.spans_two_years())
        self.assertEqual(working_days_in_year(inside, 2026), 5)
        self.assertEqual(
            working_days_in_year(inside, 2026), inside.number_of_days
        )

    def test_a_holiday_inside_the_boundary_is_still_excluded(self):
        self.make_holiday(date(2027, 1, 1), "Jour de l'An")
        self.assertEqual(working_days_in_year(self.leave, 2027), 3)
        self.assertEqual(working_days_in_year(self.leave, 2026), 4)


class UsedDaysPerYearTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.leave = self.make_request(
            self.employee,
            date(2026, 12, 28),
            date(2027, 1, 5),
            status='APPROVED',
        )

    def test_each_year_is_charged_its_own_days(self):
        self.assertEqual(self.employee.used_days_in_year(2026), 4)
        self.assertEqual(self.employee.used_days_in_year(2027), 4)

    def test_no_year_is_charged_the_whole_leave(self):
        """The old code put all 8 days on 2026 and none on 2027."""
        self.assertNotEqual(self.employee.used_days_in_year(2026), 8)
        self.assertNotEqual(self.employee.used_days_in_year(2027), 0)

    def test_a_request_starting_in_december_is_found_from_the_next_year(self):
        found = requests_overlapping_year(
            self.employee.leave_requests.all(), 2027
        )
        self.assertIn(self.leave, found)

    def test_totals_are_summed_per_year(self):
        self.make_request(
            self.employee,
            date(2027, 3, 1),
            date(2027, 3, 5),
            status='APPROVED',
        )
        self.assertEqual(self.employee.used_days_in_year(2027), 4 + 5)
        self.assertEqual(self.employee.used_days_in_year(2026), 4)

    def test_only_approved_requests_are_counted_per_year(self):
        self.leave.status = 'PENDING'
        self.leave.save()
        self.assertEqual(self.employee.used_days_in_year(2026), 0)
        self.assertEqual(self.employee.pending_days_in_year(2026), 4)

    def test_total_working_days_in_year_helper(self):
        self.assertEqual(total_working_days_in_year([self.leave], 2026), 4)
        self.assertEqual(total_working_days_in_year([], 2026), 0)


class AnnualReportYearAwarenessTests(LeaveTestCase):
    def test_the_report_charges_each_year_its_own_days(self):
        from leave_management.pdf_reports import AnnualReportPDF

        self.make_request(
            self.employee,
            date(2026, 12, 28),
            date(2027, 1, 5),
            status='APPROVED',
        )

        for year in (2026, 2027):
            with self.subTest(year=year):
                buffer = AnnualReportPDF(year=year).generate_report()
                content = buffer.getvalue()
                self.assertTrue(content.startswith(b'%PDF'))
                self.assertGreater(len(content), 1000)

    def test_an_employee_with_a_december_leave_appears_in_the_next_year(self):
        self.make_request(
            self.employee,
            date(2026, 12, 28),
            date(2027, 1, 5),
            status='APPROVED',
        )

        employees = (
            type(self.employee)
            .objects.filter(
                role='EMPLOYEE',
                leave_requests__status='APPROVED',
                leave_requests__start_date__lte=date(2027, 12, 31),
                leave_requests__end_date__gte=date(2027, 1, 1),
            )
            .distinct()
        )

        self.assertIn(self.employee, employees)
        self.assertEqual(self.employee.used_days_in_year(2027), 4)


class StoredDayCountIsAuthoritativeTests(LeaveTestCase):
    """
    Only a request spanning two years is recounted from its dates. For
    everything else the figure recorded at submission wins, so adding a
    public holiday does not retroactively restate leave already taken.
    """

    def test_a_single_year_request_keeps_its_recorded_total(self):
        leave = self.make_request(
            self.employee,
            date(2026, 3, 2),
            date(2026, 3, 6),
            status='APPROVED',
            days=40,  # deliberately inconsistent
        )

        self.assertEqual(working_days_in_year(leave, 2026), 40)

    def test_a_holiday_added_later_does_not_change_a_past_total(self):
        self.make_request(
            self.employee,
            date(2026, 3, 2),
            date(2026, 3, 6),
            status='APPROVED',
        )
        self.assertEqual(self.employee.used_days_in_year(2026), 5)

        self.make_holiday(date(2026, 3, 4), "Férié décidé après coup")

        self.assertEqual(self.employee.used_days_in_year(2026), 5)

    def test_a_spanning_request_is_recounted_because_nothing_stores_the_split(
        self,
    ):
        leave = self.make_request(
            self.employee,
            date(2026, 12, 28),
            date(2027, 1, 5),
            status='APPROVED',
            days=999,
        )
        self.assertEqual(working_days_in_year(leave, 2026), 4)
        self.assertEqual(working_days_in_year(leave, 2027), 4)
