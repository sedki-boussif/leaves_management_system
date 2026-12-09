"""
« Planning d'équipe »: who is away, and who is allowed to know.

The privacy rule is the reason this page needed a service of its own.
The brief lets employees see the team planning with "names and dates
only, never the reason", and a request that has not been decided yet is
nobody's business but its author's and its decider's. So the tests that
matter most here assert on the *response content*: a colleague's reason
and a colleague's pending request must not be in the HTML at all, not
merely hidden by a CSS class or an {% if %}.

The grid and the phone list are rendered from the same rows, so each
test that checks one checks the other through the context.
"""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from leave_management.models import Department, LeaveStatus, Role, User
from leave_management.services import planning as planning_service

from .base import PASSWORD, LeaveTestCase


class PlanningTestCase(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.formation = Department.objects.create(name='Formation')
        self.administration = Department.objects.create(name='Administration')

        self.employee.first_name = 'Sami'
        self.employee.last_name = 'Trabelsi'
        self.employee.department = self.formation
        self.employee.save()

        self.other_employee.first_name = 'Amira'
        self.other_employee.last_name = 'Jlassi'
        self.other_employee.department = self.formation
        self.other_employee.save()

        self.elsewhere = self.make_user('karim', Role.EMPLOYEE)
        self.elsewhere.first_name = 'Karim'
        self.elsewhere.last_name = 'Haddad'
        self.elsewhere.department = self.administration
        self.elsewhere.save()

    def page(self, **params):
        response = self.client.get(reverse('team_planning'), params)
        self.assertEqual(response.status_code, 200)
        return response

    def away(self, user, offset, days=2, status=LeaveStatus.APPROVED, **extra):
        start = self.today + timedelta(days=offset)
        return self.make_request(
            user,
            start,
            start + timedelta(days=days - 1),
            status=status,
            days=days,
            **extra,
        )


class PrivacyTests(PlanningTestCase):
    """What an employee is, and is not, told about a colleague."""

    def setUp(self):
        super().setUp()
        self.away(
            self.other_employee,
            2,
            status=LeaveStatus.APPROVED,
            reason='Opération du genou',
        )
        self.away(
            self.other_employee,
            8,
            status=LeaveStatus.PENDING,
            reason='Entretien ailleurs',
        )
        self.login(self.employee)

    def test_a_colleague_s_approved_leave_is_shown(self):
        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertContains(response, 'Amira Jlassi')
        states = {
            cell['state']
            for row in response.context['planning']['rows']
            if row['name'] == 'Amira Jlassi'
            for cell in row['cells']
        }
        self.assertIn('approved', states)

    def test_a_colleague_s_reason_is_never_in_the_html(self):
        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertNotContains(response, 'Opération du genou')
        self.assertNotContains(response, 'Entretien ailleurs')

    def test_a_colleague_s_pending_request_is_never_in_the_html(self):
        """
        Not hidden — absent. A request nobody has decided on is not a
        fact about the team's availability yet.
        """
        response = self.page(service=planning_service.ALL_SERVICES)

        states = {
            cell['state']
            for row in response.context['planning']['rows']
            if row['name'] == 'Amira Jlassi'
            for cell in row['cells']
        }
        self.assertNotIn('pending', states)

    def test_the_employee_s_own_pending_request_is_shown(self):
        self.away(self.employee, 4, status=LeaveStatus.PENDING)

        response = self.page(service=planning_service.ALL_SERVICES)

        states = {
            cell['state']
            for row in response.context['planning']['rows']
            if row['name'] == 'Sami Trabelsi'
            for cell in row['cells']
        }
        self.assertIn('pending', states)

    def test_their_own_hr_approved_request_is_shown_too(self):
        self.away(
            self.employee,
            4,
            status=LeaveStatus.HR_APPROVED,
            hr_reviewed_by=self.hr,
        )

        response = self.page(service=planning_service.ALL_SERVICES)

        states = {
            cell['state']
            for row in response.context['planning']['rows']
            if row['is_viewer']
            for cell in row['cells']
        }
        self.assertIn('pending', states)

    def test_their_own_reason_is_not_printed_either(self):
        """Even their own: this page is about dates."""
        self.away(
            self.employee,
            4,
            status=LeaveStatus.PENDING,
            reason='Mon motif à moi',
        )

        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertNotContains(response, 'Mon motif à moi')

    def test_a_refused_or_cancelled_request_is_not_an_absence(self):
        for status in (
            LeaveStatus.REJECTED_BY_HR,
            LeaveStatus.REJECTED_BY_CEO,
            LeaveStatus.CANCELLED,
        ):
            with self.subTest(status=status):
                self.other_employee.leave_requests.all().delete()
                self.away(self.other_employee, 3, status=status)

                response = self.page(service=planning_service.ALL_SERVICES)
                states = {
                    cell['state']
                    for row in response.context['planning']['rows']
                    if row['name'] == 'Amira Jlassi'
                    for cell in row['cells']
                }

                self.assertEqual(states, {''})

    def test_an_employee_does_not_see_the_pending_legend(self):
        response = self.page()

        self.assertFalse(response.context['planning']['shows_pending'])
        self.assertContains(response, 'Ma demande en attente')


class HRAndCEOTests(PlanningTestCase):
    """They decide on the requests, so they see them."""

    def setUp(self):
        super().setUp()
        self.away(
            self.other_employee,
            2,
            status=LeaveStatus.PENDING,
            reason='Entretien ailleurs',
        )

    def pending_states(self, response):
        return {
            cell['state']
            for row in response.context['planning']['rows']
            for cell in row['cells']
        }

    def test_hr_sees_a_pending_request(self):
        self.login(self.hr)

        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertIn('pending', self.pending_states(response))
        self.assertTrue(response.context['planning']['shows_pending'])

    def test_the_dg_sees_a_pending_request(self):
        self.login(self.ceo)

        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertIn('pending', self.pending_states(response))

    def test_a_superuser_sees_a_pending_request(self):
        self.login(self.superuser)

        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertIn('pending', self.pending_states(response))

    def test_even_they_never_see_a_reason_here(self):
        """The review screen is where a reason belongs, not the planning."""
        self.login(self.hr)

        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertNotContains(response, 'Entretien ailleurs')

    def test_the_role_check_is_the_service_s_answer(self):
        self.assertTrue(planning_service.can_see_pending(self.hr))
        self.assertTrue(planning_service.can_see_pending(self.ceo))
        self.assertTrue(planning_service.can_see_pending(self.superuser))
        self.assertFalse(planning_service.can_see_pending(self.employee))


class ServiceFilterTests(PlanningTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)

    def names(self, response):
        return [row['name'] for row in response.context['planning']['rows']]

    def test_it_defaults_to_the_viewer_s_own_service(self):
        response = self.page()

        self.assertEqual(
            response.context['selected_service'], str(self.formation.pk)
        )
        self.assertIn('Amira Jlassi', self.names(response))
        self.assertNotIn('Karim Haddad', self.names(response))

    def test_the_whole_team_can_be_asked_for(self):
        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertIn('Karim Haddad', self.names(response))

    def test_another_service_can_be_chosen(self):
        response = self.page(service=self.administration.pk)

        self.assertEqual(self.names(response), ['Karim Haddad'])

    def test_somebody_with_no_service_sees_the_whole_team(self):
        self.employee.department = None
        self.employee.save()

        response = self.page()

        self.assertEqual(
            response.context['selected_service'],
            planning_service.ALL_SERVICES,
        )
        self.assertIn('Karim Haddad', self.names(response))

    def test_an_unknown_service_shows_the_whole_team(self):
        for raw in ('999999', 'abc', ''):
            with self.subTest(service=raw):
                response = self.page(service=raw)

                self.assertEqual(response.status_code, 200)

    def test_an_empty_service_says_so(self):
        empty = Department.objects.create(name='Comptabilité')

        response = self.page(service=empty.pk)

        self.assertContains(response, 'Aucune personne dans ce service')

    def test_the_services_are_offered_in_the_filter(self):
        response = self.page()

        self.assertContains(response, 'Formation')
        self.assertContains(response, 'Administration')
        self.assertContains(response, "Toute l'équipe")


class PeriodTests(PlanningTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)

    def test_it_opens_on_a_fortnight_starting_today(self):
        response = self.page()

        self.assertEqual(response.context['planning']['start'], self.today)
        self.assertEqual(
            response.context['planning']['end'],
            self.today + timedelta(days=13),
        )
        self.assertEqual(len(response.context['planning']['days']), 14)

    def test_the_next_and_previous_fortnights(self):
        response = self.page()

        self.assertEqual(
            response.context['planning']['next_start'],
            self.today + timedelta(days=14),
        )
        self.assertEqual(
            response.context['planning']['previous_start'],
            self.today - timedelta(days=14),
        )

    def test_a_period_can_be_asked_for(self):
        wanted = self.today + timedelta(days=28)

        response = self.page(debut=wanted.isoformat())

        self.assertEqual(response.context['planning']['start'], wanted)

    def test_a_nonsense_period_shows_today_s(self):
        for raw in ('demain', '2026-13-45', ''):
            with self.subTest(debut=raw):
                response = self.page(debut=raw)

                self.assertEqual(
                    response.context['planning']['start'], self.today
                )

    def test_sundays_and_holidays_are_marked(self):
        holiday = self.today + timedelta(days=3)
        self.make_holiday(holiday, 'Fête de la Révolution')

        response = self.page()
        days = {
            day['date']: day for day in response.context['planning']['days']
        }

        self.assertTrue(days[holiday]['is_off'])
        self.assertEqual(days[holiday]['holiday'], 'Fête de la Révolution')
        sunday = next(
            day for day in days.values() if day['date'].weekday() == 6
        )
        self.assertTrue(sunday['is_off'])

    def test_today_is_marked(self):
        response = self.page()

        marked = [
            day['date']
            for day in response.context['planning']['days']
            if day['is_today']
        ]
        self.assertEqual(marked, [self.today])

    def test_a_leave_is_clipped_to_the_period(self):
        """One that started last month and ends inside the fortnight."""
        self.make_request(
            self.other_employee,
            self.today - timedelta(days=30),
            self.today + timedelta(days=1),
            status=LeaveStatus.APPROVED,
            days=20,
        )

        response = self.page(service=planning_service.ALL_SERVICES)
        row = next(
            row
            for row in response.context['planning']['rows']
            if row['name'] == 'Amira Jlassi'
        )

        self.assertEqual(row['days_away'], 2)  # today and tomorrow


class PhoneListTests(PlanningTestCase):
    """The same fortnight, grouped by day."""

    def setUp(self):
        super().setUp()
        self.login(self.employee)

    def test_it_groups_the_people_by_day(self):
        self.away(self.other_employee, 1, days=2)
        self.away(self.elsewhere, 1, days=1)

        response = self.page(service=planning_service.ALL_SERVICES)
        by_day = response.context['planning']['by_day']

        first = by_day[0]
        self.assertEqual(first['date'], self.today + timedelta(days=1))
        self.assertEqual(
            sorted(person['name'] for person in first['people']),
            ['Amira Jlassi', 'Karim Haddad'],
        )

    def test_a_day_with_nobody_away_is_left_out(self):
        self.away(self.other_employee, 1, days=1)

        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertEqual(len(response.context['planning']['by_day']), 1)

    def test_it_says_so_when_nobody_is_away(self):
        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertEqual(response.context['planning']['by_day'], [])
        self.assertContains(
            response, "Personne n'est absent sur cette période"
        )

    def test_the_list_and_the_grid_agree(self):
        self.away(self.other_employee, 2, days=3)

        response = self.page(service=planning_service.ALL_SERVICES)
        data = response.context['planning']

        from_grid = sum(row['days_away'] for row in data['rows'])
        from_list = sum(len(day['people']) for day in data['by_day'])

        self.assertEqual(from_grid, from_list)


class AccessTests(PlanningTestCase):
    def test_it_requires_a_login(self):
        response = self.client.get(reverse('team_planning'))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_every_role_may_open_it(self):
        for actor in (self.employee, self.hr, self.ceo, self.superuser):
            with self.subTest(role=actor.role):
                self.client.logout()
                self.login(actor)

                response = self.client.get(reverse('team_planning'))

                self.assertEqual(response.status_code, 200)

    def test_a_superuser_is_not_a_row(self):
        """Decision 2 of the 4a review: not an employee, not in a planning."""
        self.superuser.first_name = 'Zoubeida'
        self.superuser.last_name = 'Administratrice'
        self.superuser.save()
        self.away(self.superuser, 1)
        self.login(self.employee)

        response = self.page(service=planning_service.ALL_SERVICES)

        self.assertNotContains(response, 'Zoubeida')

    def test_hr_and_the_dg_are_rows(self):
        """They take leave like everybody else (brief)."""
        self.login(self.employee)

        response = self.page(service=planning_service.ALL_SERVICES)
        names = [row['name'] for row in response.context['planning']['rows']]

        self.assertIn(self.hr.get_full_name(), names)
        self.assertIn(self.ceo.get_full_name(), names)

    def test_the_fragment_is_returned_to_htmx(self):
        self.login(self.employee)

        response = self.client.get(
            reverse('team_planning'), HTTP_HX_REQUEST='true'
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '<!doctype html>')
        self.assertNotContains(response, 'app-sidebar')
        self.assertContains(response, 'planning-grid')


class PlanningQueryCountTests(PlanningTestCase):
    """
    Three queries for the planning itself, whatever the team size: the
    people, the leave of the fortnight, the holidays.
    """

    def build_team(self, size):
        User.objects.filter(username__startswith='equipe').delete()
        for index in range(size):
            member = User.objects.create_user(
                username=f'equipe{index}',
                email=f'equipe{index}@example.com',
                password=PASSWORD,
                first_name=f'Employé{index}',
                last_name='Test',
                role=Role.EMPLOYEE,
                department=self.formation,
            )
            self.away(member, index % 10, days=3)

    def queries_for(self, size):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.build_team(size)
        self.client.logout()
        self.login(self.employee)
        url = reverse('team_planning')
        self.client.get(url)  # warm-up

        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        return len(captured.captured_queries)

    def test_the_page_costs_the_same_for_3_and_for_30(self):
        small = self.queries_for(3)
        large = self.queries_for(30)

        self.assertEqual(
            small,
            large,
            f'{small} requêtes pour 3 personnes et {large} pour 30 — '
            f'une requête par personne est réapparue',
        )
        self.assertLessEqual(large, 12)

    def test_the_service_itself_is_three_queries(self):
        self.build_team(30)

        with self.assertNumQueries(3):
            planning_service.planning(self.employee, self.today)
