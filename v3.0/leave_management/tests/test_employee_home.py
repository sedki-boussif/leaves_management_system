"""
Accueil: the employee's home page.

From mockups/Employee_Home_Phone.html: the balance, the one button, the
next leave, the last three requests. The figures all come from
services.balance — these tests exist mostly to pin that the page shows
the *available* balance, adjustments included, because that is the number
an employee plans around and the one the submission check enforces.
"""

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from leave_management.models import LeaveAdjustment, LeaveStatus

from .base import LeaveTestCase, next_monday


class BalanceCardTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)
        self.year = timezone.localdate().year

    def home(self):
        response = self.client.get(reverse('employee_dashboard'))
        self.assertEqual(response.status_code, 200)
        return response

    def test_it_shows_the_available_days_as_the_headline(self):
        response = self.home()

        self.assertEqual(response.context['balance']['available'], 30)
        self.assertContains(response, 'jours disponibles')
        self.assertContains(response, 'Solde ' + str(self.year))

    def test_the_three_figures_under_the_bar(self):
        self.make_request(
            self.employee,
            date(self.year, 3, 2),
            date(self.year, 3, 6),
            status=LeaveStatus.APPROVED,
            days=5,
        )
        self.make_request(
            self.employee,
            next_monday(weeks=2),
            next_monday(weeks=2) + timedelta(days=2),
            days=3,
        )

        response = self.home()

        self.assertContains(response, 'Pris : 5 j')
        self.assertContains(response, 'En attente : 3 j')
        self.assertContains(response, 'Droit : 30 j')

    def test_an_hr_adjustment_is_part_of_the_headline_figure(self):
        LeaveAdjustment.objects.create(
            user=self.employee,
            year=self.year,
            days=-4,
            reason='Report pris en 2025',
            created_by=self.hr,
        )

        response = self.home()

        self.assertEqual(response.context['balance']['available'], 26)
        self.assertContains(response, 'ajustement RH')

    def test_a_pending_request_is_explained_under_the_card(self):
        self.make_request(
            self.employee,
            next_monday(weeks=2),
            next_monday(weeks=2) + timedelta(days=2),
            days=3,
        )

        response = self.home()

        self.assertContains(response, 'en attente de validation')

    def test_an_overspent_balance_says_so_instead_of_showing_a_minus(self):
        LeaveAdjustment.objects.create(
            user=self.employee,
            year=self.year,
            days=-32,
            reason='Correction',
            created_by=self.hr,
        )

        response = self.home()

        self.assertEqual(response.context['balance']['available'], -2)
        self.assertContains(response, 'jours de dépassement')

    def test_the_bar_never_overflows_its_box(self):
        """
        The widths are pc-N classes; an overspent balance must clamp at
        100 rather than ask for pc-140.
        """
        from leave_management.templatetags.components import balance_card

        card = balance_card(
            {
                'year': self.year,
                'entitlement': 10,
                'used': 14,
                'pending': 3,
                'available': -7,
            }
        )

        self.assertEqual(card['used_pc'], 100)
        self.assertEqual(card['pending_pc'], 0)

    def test_a_zero_entitlement_does_not_divide_by_zero(self):
        from leave_management.templatetags.components import balance_card

        card = balance_card(
            {
                'year': self.year,
                'entitlement': 0,
                'used': 0,
                'pending': 0,
                'available': 0,
            }
        )

        self.assertEqual(card['used_pc'], 0)


class NextLeaveTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)
        self.today = timezone.localdate()

    def home(self):
        return self.client.get(reverse('employee_dashboard'))

    def test_it_names_the_next_approved_leave_and_the_days_until_it(self):
        start = self.today + timedelta(days=19)
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=1),
            status=LeaveStatus.APPROVED,
            days=2,
        )

        response = self.home()

        self.assertContains(response, 'Prochain congé')
        self.assertContains(response, 'dans 19 jours')

    def test_the_nearest_one_wins(self):
        near = self.today + timedelta(days=5)
        far = self.today + timedelta(days=50)
        self.make_request(
            self.employee, far, far, status=LeaveStatus.APPROVED, days=1
        )
        self.make_request(
            self.employee, near, near, status=LeaveStatus.APPROVED, days=1
        )

        self.assertEqual(self.home().context['next_leave'].start_date, near)

    def test_a_leave_in_progress_is_the_next_one(self):
        """
        Somebody on leave today must not be told their next one is in
        three months.
        """
        self.make_request(
            self.employee,
            self.today - timedelta(days=2),
            self.today + timedelta(days=2),
            status=LeaveStatus.APPROVED,
            days=5,
        )

        self.assertIsNotNone(self.home().context['next_leave'])
        self.assertContains(self.home(), 'Prochain congé')

    def test_a_past_leave_is_not_the_next_one(self):
        self.make_request(
            self.employee,
            self.today - timedelta(days=30),
            self.today - timedelta(days=26),
            status=LeaveStatus.APPROVED,
            days=5,
        )

        self.assertIsNone(self.home().context['next_leave'])

    def test_a_pending_request_is_not_a_next_leave(self):
        """It is not a congé until the DG says so."""
        start = self.today + timedelta(days=10)
        self.make_request(self.employee, start, start, days=1)

        self.assertIsNone(self.home().context['next_leave'])

    def test_the_empty_state_offers_the_next_useful_action(self):
        response = self.home()

        self.assertContains(response, 'Aucun congé approuvé à venir.')
        self.assertContains(response, reverse('submit_leave_request'))


class LastThreeRequestsTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)

    def make_many(self, how_many):
        start = date(timezone.localdate().year, 1, 5)
        made = []
        for index in range(how_many):
            made.append(
                self.make_request(
                    self.employee,
                    start + timedelta(days=index * 7),
                    start + timedelta(days=index * 7),
                    status=LeaveStatus.CANCELLED,
                    days=1,
                )
            )
        return made

    def test_only_three_are_shown(self):
        self.make_many(6)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertEqual(len(response.context['leave_requests']), 3)
        self.assertEqual(response.context['request_count'], 6)
        self.assertContains(response, '3 sur 6')

    def test_the_newest_three(self):
        made = self.make_many(5)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertEqual(
            [leave.pk for leave in response.context['leave_requests']],
            [made[4].pk, made[3].pk, made[2].pk],
        )

    def test_the_link_to_the_whole_list(self):
        self.make_many(1)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, reverse('my_requests'))
        self.assertContains(response, 'Voir toutes mes demandes')

    def test_a_card_carries_the_timeline_and_the_comments(self):
        start = next_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.REJECTED_BY_HR,
            hr_reviewed_by=self.hr,
            hr_notes='Formation client prévue ce jour-là.',
        )

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'timeline__step')
        self.assertContains(response, 'Formation client prévue ce jour-là.')
        self.assertContains(response, 'Refusé (RH)')

    def test_a_cancellable_request_can_be_cancelled_from_here(self):
        leave = self.make_request(
            self.employee, next_monday(weeks=2), next_monday(weeks=2), days=1
        )

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'data-confirm="Annuler cette demande ?"')
        self.assertContains(
            response, reverse('cancel_leave_request', args=[leave.pk])
        )

    def test_cancelling_from_the_home_page_returns_to_it(self):
        leave = self.make_request(
            self.employee, next_monday(weeks=2), next_monday(weeks=2), days=1
        )

        response = self.client.post(
            reverse('cancel_leave_request', args=[leave.pk]),
            {'next': reverse('employee_dashboard')},
        )

        self.assertRedirects(response, reverse('employee_dashboard'))

    def test_the_empty_state(self):
        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, "aucune demande pour le moment")

    def test_a_colleague_s_requests_never_appear(self):
        self.make_request(
            self.other_employee,
            next_monday(),
            next_monday(),
            days=1,
            reason='Motif du collègue',
        )

        response = self.client.get(reverse('employee_dashboard'))

        self.assertEqual(response.context['request_count'], 0)
        self.assertNotContains(response, 'Motif du collègue')


class HomeForEveryRoleTests(LeaveTestCase):
    """HR and the DG take leave too, and use this same page for it."""

    def test_each_role_reaches_its_own_home(self):
        for actor in (self.employee, self.hr, self.ceo):
            with self.subTest(role=actor.role):
                self.client.logout()
                self.login(actor)

                response = self.client.get(reverse('employee_dashboard'))

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'jours disponibles')

    def test_it_greets_by_first_name(self):
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'Bonjour Employe')
