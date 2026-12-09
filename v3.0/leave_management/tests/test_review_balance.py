"""
The balance is re-read when the RH and the CEO decide, and a shortfall is
a red warning — never a refusal. The decision stays with them.
"""

from datetime import date, timedelta

from django.urls import reverse

from leave_management.models import LeaveAdjustment

from .base import LeaveTestCase, next_monday


class ReviewBalanceWarningTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.small = self.make_user('petit', 'EMPLOYEE', entitlement=3)
        start = next_monday()
        self.pending = self.make_request(
            self.small, start, start + timedelta(days=4)
        )
        self.year = start.year

    def test_the_hr_screen_shows_the_shortfall(self):
        self.login(self.hr)

        response = self.client.get(
            reverse('hr_review_request', args=[self.pending.id])
        )

        self.assertEqual(response.context['employee_stats']['remaining'], 3)
        self.assertEqual(response.context['days_charged'], 5)
        self.assertEqual(response.context['remaining_after'], -2)
        self.assertContains(response, 'dépasse le')
        self.assertContains(response, 'La décision vous appartient')

    def test_the_hr_screen_does_not_warn_when_the_balance_is_enough(self):
        self.login(self.hr)
        start = next_monday(weeks=6)
        ok_request = self.make_request(
            self.employee, start, start + timedelta(days=4)
        )

        response = self.client.get(
            reverse('hr_review_request', args=[ok_request.id])
        )

        self.assertEqual(response.context['remaining_after'], 25)
        self.assertNotContains(response, 'dépasse le')

    def test_hr_can_still_approve_despite_the_warning(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('hr_review_request', args=[self.pending.id]),
            {'decision': 'approve', 'notes': 'Accordé exceptionnellement'},
        )

        self.assertRedirects(response, reverse('hr_dashboard'))
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, 'HR_APPROVED')

    def test_the_ceo_screen_shows_the_shortfall(self):
        self.pending.status = 'HR_APPROVED'
        self.pending.hr_reviewed_by = self.hr
        self.pending.save()
        self.login(self.ceo)

        response = self.client.get(
            reverse('ceo_review_request', args=[self.pending.id])
        )

        self.assertEqual(response.context['remaining_after'], -2)
        self.assertContains(response, 'dépasse le')
        self.assertContains(response, 'La décision vous appartient')

    def test_the_ceo_can_still_approve_despite_the_warning(self):
        self.pending.status = 'HR_APPROVED'
        self.pending.hr_reviewed_by = self.hr
        self.pending.save()
        self.login(self.ceo)

        response = self.client.post(
            reverse('ceo_review_request', args=[self.pending.id]),
            {'decision': 'approve', 'notes': 'Accordé'},
        )

        self.assertRedirects(response, reverse('ceo_dashboard'))
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, 'APPROVED')
        self.assertEqual(self.small.used_days_in_year(self.year), 5)
        self.assertEqual(self.small.remaining_days_in_year(self.year), -2)

    def test_the_balance_is_re_read_at_decision_time(self):
        """
        The employee had room when they submitted; another leave was
        approved in the meantime, so the RH must see the new figure.
        """
        employee = self.make_user('tardif', 'EMPLOYEE', entitlement=10)
        start = next_monday()
        request = self.make_request(employee, start, start + timedelta(days=4))

        self.login(self.hr)
        response = self.client.get(
            reverse('hr_review_request', args=[request.id])
        )
        self.assertEqual(response.context['remaining_after'], 5)

        # Eight more days get approved elsewhere, in the same year as the
        # request under review — the screen shows that year's figures.
        year = request.start_date.year
        self.make_request(
            employee,
            date(year, 3, 2),
            date(year, 3, 11),
            status='APPROVED',
            days=8,
        )

        response = self.client.get(
            reverse('hr_review_request', args=[request.id])
        )
        self.assertEqual(response.context['employee_stats']['used'], 8)
        self.assertEqual(response.context['remaining_after'], -3)
        self.assertContains(response, 'dépasse le')

    def test_an_hr_adjustment_is_reflected_at_decision_time(self):
        LeaveAdjustment.objects.create(
            user=self.small,
            year=self.year,
            days=4,
            reason='Report exceptionnel',
            created_by=self.hr,
        )
        self.login(self.hr)

        response = self.client.get(
            reverse('hr_review_request', args=[self.pending.id])
        )

        self.assertEqual(response.context['employee_stats']['remaining'], 7)
        self.assertEqual(response.context['remaining_after'], 2)
        self.assertNotContains(response, 'dépasse le')

    def test_the_pending_total_is_shown_to_hr(self):
        self.login(self.hr)

        response = self.client.get(
            reverse('hr_review_request', args=[self.pending.id])
        )

        self.assertEqual(response.context['employee_stats']['pending'], 5)
        self.assertContains(response, 'en attente de validation')
