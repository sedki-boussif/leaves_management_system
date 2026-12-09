"""
What the employee may ask for: the balance must account for requests
already under review, and two requests may not cover the same day.
"""

from datetime import date, timedelta

from django.urls import reverse

from leave_management.models import LeaveRequest

from .base import LeaveTestCase, next_monday, same_year_monday


class AvailableBalanceTests(LeaveTestCase):
    """
    remaining_days ignores PENDING and HR_APPROVED requests, so an
    employee with 30 days could submit 30 days, then 30 more, and keep
    going: nothing was deducted until the CEO signed.
    """

    def setUp(self):
        super().setUp()
        self.year = date.today().year

    def test_pending_days_are_counted(self):
        self.make_request(
            self.employee, date(self.year, 3, 2), date(self.year, 3, 6),
            status='PENDING', days=5,
        )
        self.assertEqual(self.employee.pending_days, 5)
        self.assertEqual(self.employee.remaining_days, 30)
        self.assertEqual(self.employee.available_days, 25)

    def test_hr_approved_days_are_counted(self):
        self.make_request(
            self.employee, date(self.year, 3, 2), date(self.year, 3, 6),
            status='HR_APPROVED', days=5,
        )
        self.assertEqual(self.employee.available_days, 25)

    def test_refused_and_cancelled_days_are_not_counted(self):
        for status in ('REJECTED_BY_HR', 'REJECTED_BY_CEO', 'CANCELLED'):
            self.make_request(
                self.employee, date(self.year, 4, 6), date(self.year, 4, 10),
                status=status, days=5,
            )
        self.assertEqual(self.employee.pending_days, 0)
        self.assertEqual(self.employee.available_days, 30)

    def test_approved_days_are_in_used_not_in_pending(self):
        self.make_request(
            self.employee, date(self.year, 3, 2), date(self.year, 3, 6),
            status='APPROVED', days=5,
        )
        self.assertEqual(self.employee.used_days, 5)
        self.assertEqual(self.employee.pending_days, 0)
        self.assertEqual(self.employee.remaining_days, 25)
        self.assertEqual(self.employee.available_days, 25)

    def test_an_adjustment_raises_what_is_available(self):
        from leave_management.models import LeaveAdjustment
        LeaveAdjustment.objects.create(
            user=self.employee, year=self.year, days=5,
            reason='Report', created_by=self.hr,
        )
        self.make_request(
            self.employee, date(self.year, 3, 2), date(self.year, 3, 6),
            status='PENDING', days=5,
        )
        self.assertEqual(self.employee.available_days, 30)


class OverBookingTests(LeaveTestCase):

    def submit(self, user, start, end):
        return self.client.post(
            reverse('submit_leave_request'),
            {'start_date': start.isoformat(), 'end_date': end.isoformat(),
             'reason': 'Congé'},
        )

    def test_a_second_request_beyond_the_balance_is_refused(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=6)
        self.login(small)

        first = same_year_monday()
        response = self.submit(small, first, first + timedelta(days=4))
        self.assertRedirects(response, reverse('dashboard'),
                             target_status_code=302)
        self.assertEqual(small.pending_days_in_year(first.year), 5)

        # 5 days are already committed; only 1 is left.
        second = same_year_monday(weeks=4)
        response = self.submit(small, second, second + timedelta(days=4))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(LeaveRequest.objects.filter(user=small).count(), 1)

    def test_the_refusal_names_the_available_balance_and_the_pending_days(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=6)
        self.login(small)

        first = same_year_monday()
        self.submit(small, first, first + timedelta(days=4))

        second = same_year_monday(weeks=4)
        response = self.submit(small, second, second + timedelta(days=4))

        self.assertContains(response, 'Solde insuffisant')
        self.assertContains(response, 'solde disponible est de 1 jour')
        self.assertContains(response, '5 jour(s) déjà en attente de validation')

    def test_a_request_within_the_available_balance_is_accepted(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=6)
        self.login(small)

        first = same_year_monday()
        self.submit(small, first, first + timedelta(days=4))

        # One day left, one day asked for.
        second = same_year_monday(weeks=4)
        response = self.submit(small, second, second)

        self.assertRedirects(response, reverse('dashboard'),
                             target_status_code=302)
        self.assertEqual(LeaveRequest.objects.filter(user=small).count(), 2)

    def test_an_hr_approved_request_also_blocks_over_booking(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=6)
        start = same_year_monday()
        self.make_request(
            small, start, start + timedelta(days=4),
            status='HR_APPROVED', hr_reviewed_by=self.hr,
        )
        self.login(small)

        second = same_year_monday(weeks=4)
        response = self.submit(small, second, second + timedelta(days=4))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Solde insuffisant')

    def test_the_submit_page_states_the_available_balance(self):
        self.login(self.employee)
        # The page shows the CURRENT year's figures, so the request has to
        # sit in the current year whenever the suite happens to run.
        year = date.today().year
        self.make_request(
            self.employee, date(year, 3, 2), date(year, 3, 6), days=5
        )

        response = self.client.get(reverse('submit_leave_request'))

        self.assertContains(response, 'Solde disponible : 25 jours')
        self.assertContains(response, 'dont 5 en attente de validation')

    def test_the_dashboard_states_the_available_balance(self):
        self.login(self.employee)
        year = date.today().year
        self.make_request(
            self.employee, date(year, 3, 2), date(year, 3, 6), days=5
        )

        response = self.client.get(reverse('employee_dashboard'))

        self.assertEqual(response.context['pending_days'], 5)
        self.assertEqual(response.context['available_days'], 25)
        self.assertContains(response, 'en attente de validation')


class OverlapTests(LeaveTestCase):

    def submit(self, start, end):
        return self.client.post(
            reverse('submit_leave_request'),
            {'start_date': start.isoformat(), 'end_date': end.isoformat()},
        )

    def setUp(self):
        super().setUp()
        self.start = next_monday()
        self.end = self.start + timedelta(days=4)
        self.login(self.employee)

    def existing(self, status='PENDING'):
        return self.make_request(
            self.employee, self.start, self.end, status=status
        )

    def test_the_exact_same_dates_are_refused(self):
        self.existing()

        response = self.submit(self.start, self.end)

        self.assertContains(response, 'déjà une demande sur cette période')
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_a_request_starting_inside_an_existing_one_is_refused(self):
        self.existing()

        response = self.submit(self.start + timedelta(days=2),
                               self.end + timedelta(days=3))

        self.assertContains(response, 'déjà une demande sur cette période')
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_a_request_ending_inside_an_existing_one_is_refused(self):
        self.existing()

        response = self.submit(self.start - timedelta(days=3),
                               self.start + timedelta(days=1))

        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_a_request_swallowing_an_existing_one_is_refused(self):
        self.existing()

        response = self.submit(self.start - timedelta(days=3),
                               self.end + timedelta(days=3))

        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_a_single_overlapping_day_is_enough_to_refuse(self):
        self.existing()

        response = self.submit(self.end, self.end + timedelta(days=4))

        self.assertContains(response, 'déjà une demande sur cette période')
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_adjacent_dates_are_accepted(self):
        self.existing()

        response = self.submit(self.end + timedelta(days=1),
                               self.end + timedelta(days=5))

        self.assertRedirects(response, reverse('dashboard'),
                             target_status_code=302)
        self.assertEqual(LeaveRequest.objects.count(), 2)

    def test_an_approved_request_blocks_the_same_dates(self):
        self.existing(status='APPROVED')

        response = self.submit(self.start, self.end)

        self.assertContains(response, 'déjà une demande sur cette période')

    def test_an_hr_approved_request_blocks_the_same_dates(self):
        self.existing(status='HR_APPROVED')

        response = self.submit(self.start, self.end)

        self.assertContains(response, 'déjà une demande sur cette période')

    def test_a_refused_request_does_not_block_the_dates(self):
        for status in ('REJECTED_BY_HR', 'REJECTED_BY_CEO', 'CANCELLED'):
            with self.subTest(status=status):
                LeaveRequest.objects.all().delete()
                self.existing(status=status)

                response = self.submit(self.start, self.end)

                self.assertRedirects(response, reverse('dashboard'),
                                     target_status_code=302)
                self.assertEqual(
                    LeaveRequest.objects.filter(status='PENDING').count(), 1
                )

    def test_a_colleagues_request_does_not_block_the_dates(self):
        self.make_request(self.other_employee, self.start, self.end)

        response = self.submit(self.start, self.end)

        self.assertRedirects(response, reverse('dashboard'),
                             target_status_code=302)

    def test_the_refusal_names_the_clashing_dates_and_status(self):
        self.existing()

        response = self.submit(self.start, self.end)

        self.assertContains(response, self.start.strftime('%d/%m/%Y'))
        self.assertContains(response, self.end.strftime('%d/%m/%Y'))
        self.assertContains(response, 'En attente RH')


class YearSpanningBalanceTests(LeaveTestCase):
    """
    A leave across 31 December is checked against each year's own
    available balance, not against one year's for all of it.
    """

    def test_each_year_is_checked_separately(self):
        from leave_management.views import submit_request_atomically

        employee = self.make_user('frontiere', 'EMPLOYEE', entitlement=3)
        leave = LeaveRequest(
            user=employee,
            start_date=date(2026, 12, 28),
            end_date=date(2027, 1, 5),
            number_of_days=8,
        )

        class FakeRequest:
            pass
        http = FakeRequest()
        http.user = employee

        error = submit_request_atomically(http, leave)

        # 4 days are asked of a 3-day entitlement in 2026.
        self.assertIsNotNone(error)
        self.assertIn('Solde insuffisant', error)
        self.assertIn('2026', error)

    def test_it_passes_when_both_years_have_room(self):
        from leave_management.views import submit_request_atomically

        employee = self.make_user('frontiere', 'EMPLOYEE', entitlement=10)
        leave = LeaveRequest(
            user=employee,
            start_date=date(2026, 12, 28),
            end_date=date(2027, 1, 5),
            number_of_days=8,
        )

        class FakeRequest:
            pass
        http = FakeRequest()
        http.user = employee

        error = submit_request_atomically(http, leave)

        self.assertIsNone(error, error)
        self.assertEqual(employee.used_days_in_year(2026), 0)
        self.assertEqual(employee.pending_days_in_year(2026), 4)
        self.assertEqual(employee.pending_days_in_year(2027), 4)
