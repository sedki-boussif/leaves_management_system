"""
"Mes demandes": the employee's own list.

Its own screen since the 4a review (decision 3), so the home page can
stay short. The filters and the pagination are HTMX, and the same URL
parameters have to work without it — a phone with a failed script
download must still filter. Every test here therefore exercises the
plain GET path, and the HTMX-fragment tests assert the fragment is the
same list.
"""

from datetime import date, timedelta

from django.urls import reverse

from leave_management.models import LeaveRequest, LeaveStatus

from .base import LeaveTestCase, next_monday


class MyRequestsPageTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)
        self.year = date.today().year
        self.approved = self.make_request(
            self.employee,
            date(self.year, 3, 2),
            date(self.year, 3, 6),
            status=LeaveStatus.APPROVED,
            days=5,
            ceo_notes='Bon congé.',
            ceo_decision_by=self.ceo,
        )
        self.pending = self.make_request(
            self.employee,
            next_monday(weeks=2),
            next_monday(weeks=2) + timedelta(days=2),
            days=3,
        )

    def test_it_lists_the_employee_s_requests(self):
        response = self.client.get(reverse('my_requests'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total'], 2)

    def test_the_newest_is_first(self):
        response = self.client.get(reverse('my_requests'))

        listed = list(response.context['page'].object_list)
        self.assertEqual(listed[0], self.pending)

    def test_it_shows_the_status_badge_the_timeline_and_the_comment(self):
        response = self.client.get(reverse('my_requests'))

        self.assertContains(response, 'Approuvé')
        self.assertContains(response, 'badge-status')
        self.assertContains(response, 'timeline__step')
        self.assertContains(response, 'Bon congé.')
        self.assertContains(response, 'Décision DG')

    def test_it_states_the_working_days(self):
        response = self.client.get(reverse('my_requests'))

        self.assertContains(response, '5 j ouvrables')
        self.assertContains(response, '3 j ouvrables')

    def test_a_colleague_s_requests_are_not_listed(self):
        self.make_request(
            self.other_employee,
            date(self.year, 4, 6),
            date(self.year, 4, 10),
            days=5,
            reason='Motif du collègue',
        )

        response = self.client.get(reverse('my_requests'))

        self.assertEqual(response.context['total'], 2)
        self.assertNotContains(response, 'Motif du collègue')

    def test_an_employee_with_nothing_sees_the_empty_state(self):
        self.client.logout()
        self.login(self.other_employee)

        response = self.client.get(reverse('my_requests'))

        self.assertContains(response, "aucune demande pour le moment")
        self.assertContains(response, reverse('submit_leave_request'))

    def test_it_requires_a_login(self):
        self.client.logout()

        response = self.client.get(reverse('my_requests'))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_hr_and_the_dg_see_their_own_list_on_the_same_page(self):
        """Everyone takes leave, including the RH and the DG (brief)."""
        for actor in (self.hr, self.ceo):
            with self.subTest(role=actor.role):
                self.client.logout()
                self.login(actor)
                own = self.make_request(
                    actor, next_monday(weeks=6), next_monday(weeks=6), days=1
                )

                response = self.client.get(reverse('my_requests'))

                self.assertEqual(
                    list(response.context['page'].object_list), [own]
                )


class FilterTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)
        self.this_year = date.today().year
        self.old = self.make_request(
            self.employee,
            date(self.this_year - 1, 3, 2),
            date(self.this_year - 1, 3, 6),
            status=LeaveStatus.APPROVED,
            days=5,
        )
        self.rejected = self.make_request(
            self.employee,
            date(self.this_year, 5, 4),
            date(self.this_year, 5, 6),
            status=LeaveStatus.REJECTED_BY_HR,
            days=3,
        )
        self.pending = self.make_request(
            self.employee,
            next_monday(weeks=2),
            next_monday(weeks=2) + timedelta(days=2),
            days=3,
        )

    def listed(self, **params):
        response = self.client.get(reverse('my_requests'), params)
        self.assertEqual(response.status_code, 200)
        return list(response.context['page'].object_list)

    def test_no_filter_lists_everything(self):
        self.assertEqual(len(self.listed()), 3)

    def test_the_year_filter(self):
        self.assertEqual(self.listed(annee=self.this_year - 1), [self.old])

    def test_the_year_filter_keeps_a_leave_that_runs_into_the_next_year(self):
        """
        A leave from 28 December to 5 January belongs to both years, so
        it appears under both — the same rule the balance uses.
        """
        spanning = self.make_request(
            self.employee,
            date(self.this_year, 12, 28),
            date(self.this_year + 1, 1, 5),
            status=LeaveStatus.APPROVED,
            days=8,
        )

        self.assertIn(spanning, self.listed(annee=self.this_year))
        self.assertIn(spanning, self.listed(annee=self.this_year + 1))

    def test_the_status_filter(self):
        self.assertEqual(
            self.listed(statut=LeaveStatus.REJECTED_BY_HR), [self.rejected]
        )

    def test_both_filters_together(self):
        self.assertEqual(
            self.listed(
                annee=self.this_year, statut=LeaveStatus.REJECTED_BY_HR
            ),
            [self.rejected],
        )

    def test_a_filter_matching_nothing_says_so_and_offers_a_way_back(self):
        response = self.client.get(
            reverse('my_requests'),
            {'annee': self.this_year - 1, 'statut': LeaveStatus.CANCELLED},
        )

        self.assertContains(response, 'Aucune demande ne correspond')
        self.assertContains(response, reverse('my_requests'))

    def test_an_unknown_year_is_ignored_rather_than_an_error(self):
        self.assertEqual(len(self.listed(annee='1998')), 3)
        self.assertEqual(len(self.listed(annee='abc')), 3)
        self.assertEqual(len(self.listed(annee='')), 3)

    def test_an_unknown_status_is_ignored(self):
        self.assertEqual(len(self.listed(statut='INVENTED')), 3)

    def test_the_year_options_cover_the_requests_and_the_current_year(self):
        response = self.client.get(reverse('my_requests'))

        self.assertIn(self.this_year, response.context['years'])
        self.assertIn(self.this_year - 1, response.context['years'])
        # Newest year first.
        self.assertEqual(
            response.context['years'],
            sorted(response.context['years'], reverse=True),
        )

    def test_the_status_options_use_the_short_labels(self):
        response = self.client.get(reverse('my_requests'))

        labels = dict(response.context['statuses'])
        self.assertEqual(labels[LeaveStatus.HR_APPROVED], 'Chez le DG')
        self.assertEqual(labels[LeaveStatus.REJECTED_BY_HR], 'Refusé (RH)')

    def test_the_selected_filters_come_back_in_the_form(self):
        response = self.client.get(
            reverse('my_requests'),
            {'annee': self.this_year, 'statut': LeaveStatus.PENDING},
        )

        self.assertEqual(response.context['selected_year'], self.this_year)
        self.assertEqual(
            response.context['selected_status'], LeaveStatus.PENDING
        )
        self.assertContains(
            response, f'value="{self.this_year}" selected', html=False
        )


class FragmentTests(LeaveTestCase):
    """The HTMX endpoint returns the list and nothing around it."""

    def setUp(self):
        super().setUp()
        self.login(self.employee)
        self.make_request(
            self.employee,
            next_monday(weeks=2),
            next_monday(weeks=2) + timedelta(days=2),
            days=3,
        )

    def test_the_fragment_has_no_page_shell(self):
        response = self.client.get(reverse('my_requests_list'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '<!doctype html>')
        self.assertNotContains(response, 'app-sidebar')
        self.assertContains(response, 'request-card')

    def test_the_fragment_honours_the_filters(self):
        response = self.client.get(
            reverse('my_requests_list'), {'statut': LeaveStatus.APPROVED}
        )

        self.assertEqual(response.context['total'], 0)

    def test_the_fragment_requires_a_login(self):
        self.client.logout()

        response = self.client.get(reverse('my_requests_list'))

        self.assertEqual(response.status_code, 302)

    def test_the_fragment_only_ever_shows_the_caller_s_own_requests(self):
        self.client.logout()
        self.login(self.other_employee)

        response = self.client.get(reverse('my_requests_list'))

        self.assertEqual(response.context['total'], 0)


class PaginationTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)
        start = date(date.today().year, 1, 5)
        for index in range(23):
            LeaveRequest.objects.create(
                user=self.employee,
                start_date=start + timedelta(days=index * 7),
                end_date=start + timedelta(days=index * 7),
                number_of_days=1,
                status=LeaveStatus.CANCELLED,
            )

    def test_twenty_per_page(self):
        response = self.client.get(reverse('my_requests'))

        self.assertEqual(len(response.context['page'].object_list), 20)
        self.assertEqual(response.context['page'].paginator.num_pages, 2)
        self.assertContains(response, 'Page 1 sur 2')

    def test_the_second_page(self):
        response = self.client.get(reverse('my_requests'), {'page': 2})

        self.assertEqual(len(response.context['page'].object_list), 3)
        self.assertContains(response, 'Précédent')

    def test_a_page_out_of_range_shows_the_last_one(self):
        response = self.client.get(reverse('my_requests'), {'page': 99})

        self.assertEqual(response.context['page'].number, 2)

    def test_a_nonsense_page_shows_the_first(self):
        response = self.client.get(reverse('my_requests'), {'page': 'abc'})

        self.assertEqual(response.context['page'].number, 1)

    def test_no_pager_with_a_single_page(self):
        LeaveRequest.objects.filter(user=self.employee).delete()
        self.make_request(self.employee, next_monday(), next_monday(), days=1)

        response = self.client.get(reverse('my_requests'))

        self.assertNotContains(response, 'Page 1 sur')

    def test_a_page_link_keeps_the_filters(self):
        response = self.client.get(
            reverse('my_requests'), {'statut': LeaveStatus.CANCELLED}
        )

        self.assertContains(response, 'page=2&amp;statut=CANCELLED')


class CancelFromMyRequestsTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)
        self.pending = self.make_request(
            self.employee,
            next_monday(weeks=2),
            next_monday(weeks=2) + timedelta(days=2),
            days=3,
        )

    def test_a_cancellable_request_offers_annuler_through_the_dialog(self):
        response = self.client.get(reverse('my_requests'))

        self.assertContains(response, 'data-confirm="Annuler cette demande ?"')
        self.assertContains(
            response, reverse('cancel_leave_request', args=[self.pending.pk])
        )

    def test_a_decided_request_does_not(self):
        self.pending.status = LeaveStatus.APPROVED
        self.pending.save()

        response = self.client.get(reverse('my_requests'))

        self.assertNotContains(
            response, 'data-confirm="Annuler cette demande ?"'
        )

    def test_cancelling_returns_to_the_list_with_a_toast(self):
        response = self.client.post(
            reverse('cancel_leave_request', args=[self.pending.pk]),
            {'next': reverse('my_requests')},
            follow=True,
        )

        self.assertRedirects(response, reverse('my_requests'))
        self.assertContains(response, 'Demande de congé annulée.')
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, LeaveStatus.CANCELLED)

    def test_without_a_next_it_still_goes_to_the_dashboard(self):
        """The old behaviour, which the rest of the application relies on."""
        response = self.client.post(
            reverse('cancel_leave_request', args=[self.pending.pk])
        )

        self.assertRedirects(
            response, reverse('dashboard'), target_status_code=302
        )

    def test_an_off_site_next_is_refused(self):
        response = self.client.post(
            reverse('cancel_leave_request', args=[self.pending.pk]),
            {'next': 'https://ailleurs.example.com/piege'},
        )

        self.assertRedirects(
            response, reverse('dashboard'), target_status_code=302
        )

    def test_somebody_else_s_request_cannot_be_cancelled(self):
        theirs = self.make_request(
            self.other_employee, next_monday(weeks=3), next_monday(weeks=3)
        )

        response = self.client.post(
            reverse('cancel_leave_request', args=[theirs.pk]),
            {'next': reverse('my_requests')},
        )

        self.assertEqual(response.status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.status, LeaveStatus.PENDING)
