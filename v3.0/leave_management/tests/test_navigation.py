"""
The app shell: who sees which menu, what the badges count, and what the
whole thing costs in queries.

The menu is defined in services/navigation.py and reaches the templates
through context_processors.shell, so these tests exercise both.
"""

from datetime import timedelta

from django.test import override_settings
from django.urls import reverse

from leave_management.models import (
    Department,
    LeaveAdjustment,
    LeaveRequest,
    LeaveStatus,
    Role,
    User,
)
from leave_management.services import navigation

from .base import (
    FAST_HASHERS,
    PASSWORD,
    PLAIN_STATIC,
    LeaveTestCase,
    next_monday,
)


class MenuPerRoleTests(LeaveTestCase):
    """Each role gets the entries the brief's layout table gives it."""

    def labels_for(self, user):
        menu = navigation.menu_for(user)
        return [item.label for item in menu.all_items]

    def test_an_employee_sees_only_their_own_entries(self):
        self.assertEqual(
            self.labels_for(self.employee),
            [
                'Accueil',
                'Nouvelle demande',
                'Mes demandes',
                "Planning d'équipe",
            ],
        )

    def test_an_employee_has_no_personal_section(self):
        """Their whole menu is personal; a second section would repeat it."""
        self.assertEqual(navigation.menu_for(self.employee).personal, [])

    def test_hr_sees_the_hr_entries(self):
        self.assertEqual(
            self.labels_for(self.hr),
            [
                'Accueil',
                'Employés et soldes',
                'Jours fériés',
                'Rapports',
                'Nouvelle demande',
                'Mes demandes',
            ],
        )

    def test_the_ceo_sees_decisions_first(self):
        labels = self.labels_for(self.ceo)
        self.assertEqual(labels[0], 'Décisions')
        self.assertIn('Employés et soldes', labels)
        self.assertIn('Rapports', labels)

    def test_a_superuser_gets_the_hr_menu(self):
        """createsuperuser leaves role=EMPLOYEE; the brief says HR menu."""
        self.assertEqual(self.superuser.role, Role.EMPLOYEE)
        self.assertEqual(
            self.labels_for(self.superuser), self.labels_for(self.hr)
        )

    def test_an_anonymous_visitor_gets_nothing(self):
        from django.contrib.auth.models import AnonymousUser

        menu = navigation.menu_for(AnonymousUser())
        self.assertEqual(menu.all_items, [])
        self.assertEqual(menu.bottom_items, [])

    def test_none_gets_nothing(self):
        self.assertEqual(navigation.menu_for(None).all_items, [])

    def test_hr_and_ceo_can_also_take_leave(self):
        """The brief: they take leave too, so Mes congés is theirs as well."""
        for user in (self.hr, self.ceo):
            with self.subTest(role=user.role):
                personal = [
                    item.label for item in navigation.menu_for(user).personal
                ]
                self.assertEqual(
                    personal, ['Nouvelle demande', 'Mes demandes']
                )

    def test_every_entry_resolves_to_a_real_url(self):
        """A menu entry pointing nowhere would be a 500 on every page."""
        for user in (self.employee, self.hr, self.ceo, self.superuser):
            for item in navigation.menu_for(user).all_items:
                with self.subTest(role=user.role, label=item.label):
                    self.assertTrue(
                        item.url.startswith('/etoile-formation-conge/')
                    )

    def test_the_user_menu_entries_resolve(self):
        for item in navigation.user_menu_items():
            with self.subTest(label=item.label):
                self.assertTrue(
                    item.url.startswith('/etoile-formation-conge/')
                )


class BottomBarTests(LeaveTestCase):
    def bottom_for(self, user):
        return [
            item.short_label for item in navigation.menu_for(user).bottom_items
        ]

    def test_the_employee_bottom_bar(self):
        self.assertEqual(
            self.bottom_for(self.employee),
            ['Accueil', 'Demander', 'Mes demandes', 'Planning'],
        )

    def test_the_hr_bottom_bar(self):
        self.assertEqual(self.bottom_for(self.hr), ['À traiter', 'Employés'])

    def test_the_ceo_bottom_bar(self):
        self.assertEqual(self.bottom_for(self.ceo), ['Décisions', 'Employés'])

    def test_it_never_holds_more_than_four(self):
        for user in (self.employee, self.hr, self.ceo, self.superuser):
            with self.subTest(role=user.role):
                self.assertLessEqual(
                    len(navigation.menu_for(user).bottom_items), 4
                )

    def test_a_short_label_falls_back_to_the_full_one(self):
        item = navigation.MenuItem(
            label='Jours fériés', url_name='manage_holidays', icon='calendar3'
        )
        self.assertEqual(item.short_label, 'Jours fériés')


class BadgeCountTests(LeaveTestCase):
    def test_no_badge_when_there_is_nothing_waiting(self):
        for item in navigation.menu_for(self.hr).all_items:
            with self.subTest(label=item.label):
                self.assertIsNone(item.badge)

    def test_hr_sees_the_number_waiting_for_hr(self):
        start = next_monday()
        for index in range(3):
            self.make_request(
                self.employee,
                start + timedelta(weeks=index * 2),
                start + timedelta(weeks=index * 2, days=2),
            )

        accueil = navigation.menu_for(self.hr).items[0]
        self.assertEqual(accueil.label, 'Accueil')
        self.assertEqual(accueil.badge, 3)
        self.assertEqual(accueil.badge_tone, 'todo')

    def test_the_ceo_sees_the_number_waiting_for_the_ceo(self):
        start = next_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=2),
            status=LeaveStatus.HR_APPROVED,
            hr_reviewed_by=self.hr,
        )

        decisions = navigation.menu_for(self.ceo).items[0]
        self.assertEqual(decisions.label, 'Décisions')
        self.assertEqual(decisions.badge, 1)

    def test_the_two_queues_do_not_leak_into_each_other(self):
        start = next_monday()
        self.make_request(self.employee, start, start + timedelta(days=2))

        self.assertEqual(navigation.menu_for(self.hr).items[0].badge, 1)
        self.assertIsNone(navigation.menu_for(self.ceo).items[0].badge)

    def test_hr_sees_negative_balances_as_an_alert(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=2)
        self.make_request(
            small,
            next_monday(),
            next_monday() + timedelta(days=6),
            status=LeaveStatus.APPROVED,
            days=10,
        )

        employees_item = next(
            item
            for item in navigation.menu_for(self.hr).items
            if item.label == 'Employés et soldes'
        )
        self.assertEqual(employees_item.badge, 1)
        self.assertEqual(employees_item.badge_tone, 'alert')

    def test_an_adjustment_can_clear_a_negative_balance(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=2)
        self.make_request(
            small,
            next_monday(),
            next_monday() + timedelta(days=6),
            status=LeaveStatus.APPROVED,
            days=10,
        )
        counts = navigation.badge_counts(self.hr)
        self.assertEqual(counts['negative_balances'], 1)

        LeaveAdjustment.objects.create(
            user=small,
            year=next_monday().year,
            days=20,
            reason='Report exceptionnel',
            created_by=self.hr,
        )

        self.assertEqual(
            navigation.badge_counts(self.hr)['negative_balances'], 0
        )

    def test_an_employee_never_pays_for_a_count(self):
        """Their menu shows no badge, so it must issue no query."""
        with self.assertNumQueries(0):
            navigation.menu_for(self.employee)


class BadgeQueryCountTests(LeaveTestCase):
    """
    The brief: badge counts must cost a constant number of queries. Three,
    whatever the role and however many employees and requests exist.
    """

    def build_team(self, size):
        User.objects.filter(username__startswith='equipe').delete()
        start = next_monday()
        for index in range(size):
            employee = User.objects.create_user(
                username=f'equipe{index}',
                email=f'equipe{index}@example.com',
                password=PASSWORD,
                role=Role.EMPLOYEE,
                leave_entitlement=30,
            )
            for offset, status in enumerate(
                (
                    LeaveStatus.PENDING,
                    LeaveStatus.HR_APPROVED,
                    LeaveStatus.APPROVED,
                )
            ):
                LeaveRequest.objects.create(
                    user=employee,
                    start_date=start + timedelta(days=offset * 3),
                    end_date=start + timedelta(days=offset * 3 + 2),
                    number_of_days=3,
                    status=status,
                )

    def test_three_queries_for_three_employees(self):
        self.build_team(3)
        with self.assertNumQueries(3):
            navigation.badge_counts(self.hr)

    def test_still_three_for_thirty(self):
        self.build_team(30)
        with self.assertNumQueries(3):
            navigation.badge_counts(self.hr)

    def test_the_menu_itself_is_three_queries_for_hr(self):
        self.build_team(30)
        with self.assertNumQueries(3):
            navigation.menu_for(self.hr)

    def test_and_three_for_the_ceo(self):
        self.build_team(30)
        with self.assertNumQueries(3):
            navigation.menu_for(self.ceo)

    def test_and_three_for_a_superuser(self):
        self.build_team(30)
        with self.assertNumQueries(3):
            navigation.menu_for(self.superuser)


@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
)
class ShellRenderTests(LeaveTestCase):
    """What actually comes out of base.html."""

    def test_the_sidebar_lists_the_role_s_entries(self):
        self.login(self.hr)

        response = self.client.get(reverse('hr_dashboard'))

        self.assertContains(response, 'Employés et soldes')
        self.assertContains(response, 'Jours fériés')
        self.assertContains(response, 'Mes congés')

    def test_the_brand_block_is_present(self):
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'ÉF')
        self.assertContains(response, 'Étoile Formation')
        self.assertContains(response, 'Gestion des congés')

    def test_the_bottom_bar_is_rendered(self):
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'app-bottombar')
        self.assertContains(response, 'Navigation principale')

    def test_the_active_entry_is_marked(self):
        """
        aria-current="page" is what tells a screen reader where it is.
        Matched by proximity rather than exact whitespace, so reformatting
        the template does not fail this.
        """
        self.login(self.hr)

        body = self.client.get(reverse('manage_holidays')).content.decode()
        target = f'href="{reverse("manage_holidays")}"'

        self.assertIn(target, body)
        after = body[body.index(target) : body.index(target) + 120]
        self.assertIn('aria-current="page"', after)

    def test_only_the_active_entry_is_marked(self):
        self.login(self.hr)

        body = self.client.get(reverse('manage_holidays')).content.decode()

        # The sidebar and the bottom bar can each mark the same page, so
        # at most two: never a third entry claiming to be current.
        self.assertLessEqual(body.count('aria-current="page"'), 2)

    def test_the_skip_link_comes_first(self):
        self.login(self.employee)

        body = self.client.get(reverse('employee_dashboard')).content.decode()

        self.assertIn('Aller au contenu', body)
        self.assertLess(body.index('skip-link'), body.index('app-sidebar'))

    def test_the_page_declares_french(self):
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, '<html lang="fr">')

    def test_the_user_card_shows_the_role(self):
        self.login(self.hr)

        response = self.client.get(reverse('hr_dashboard'))

        self.assertContains(response, 'Ressources humaines')

    def test_the_user_menu_offers_the_three_entries(self):
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'Mon profil')
        self.assertContains(response, 'Changer mon mot de passe')
        self.assertContains(response, 'Déconnexion')

    def test_logout_is_a_post(self):
        self.login(self.employee)

        body = self.client.get(reverse('employee_dashboard')).content.decode()

        self.assertIn(f'method="post" action="{reverse("logout")}"', body)

    def test_the_theme_and_scripts_are_self_hosted(self):
        self.login(self.employee)

        body = self.client.get(reverse('employee_dashboard')).content.decode()

        self.assertIn('css/app.css', body)
        self.assertIn('js/htmx.min.js', body)
        self.assertIn('js/app.js', body)
        self.assertNotIn('//cdn', body)
        self.assertNotIn('googleapis', body)

    def test_the_csrf_token_is_available_to_htmx(self):
        self.login(self.employee)

        response = self.client.get(reverse('employee_dashboard'))

        self.assertContains(response, 'name="csrf-token"')

    def test_the_confirm_dialog_is_rendered_once(self):
        self.login(self.employee)

        body = self.client.get(reverse('employee_dashboard')).content.decode()

        self.assertEqual(body.count('id="app-confirm"'), 1)

    def test_the_badge_appears_in_the_sidebar(self):
        start = next_monday()
        self.make_request(self.employee, start, start + timedelta(days=2))
        self.login(self.hr)

        response = self.client.get(reverse('hr_dashboard'))

        self.assertContains(response, 'nav-badge--todo')

    def test_the_gallery_link_is_hidden_from_hr(self):
        self.login(self.hr)

        response = self.client.get(reverse('hr_dashboard'))

        self.assertNotContains(response, 'components_gallery')
        self.assertNotContains(response, 'Composants')


@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
)
class ShellQueryCountTests(LeaveTestCase):
    """
    The shell is on every page, so its cost is paid everywhere. It must not
    grow with the team.
    """

    def build_team(self, size):
        User.objects.filter(username__startswith='equipe').delete()
        start = next_monday()
        for index in range(size):
            employee = User.objects.create_user(
                username=f'equipe{index}',
                email=f'equipe{index}@example.com',
                password=PASSWORD,
                role=Role.EMPLOYEE,
                leave_entitlement=30,
            )
            LeaveRequest.objects.create(
                user=employee,
                start_date=start,
                end_date=start + timedelta(days=2),
                number_of_days=3,
                status=LeaveStatus.PENDING,
            )

    def queries_for(self, size, url, actor):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.build_team(size)
        self.client.logout()
        self.login(actor)
        self.client.get(url)  # warm-up

        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        return len(captured.captured_queries)

    def test_the_profile_page_cost_is_constant(self):
        url = reverse('profile')
        self.assertEqual(
            self.queries_for(3, url, self.hr),
            self.queries_for(30, url, self.hr),
        )

    def test_the_password_page_cost_is_constant(self):
        url = reverse('password_change')
        self.assertEqual(
            self.queries_for(3, url, self.hr),
            self.queries_for(30, url, self.hr),
        )

    def test_the_holidays_page_cost_is_constant(self):
        url = reverse('manage_holidays')
        self.assertEqual(
            self.queries_for(3, url, self.hr),
            self.queries_for(30, url, self.hr),
        )


@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
    DEBUG=True,
)
class GalleryTests(LeaveTestCase):
    def test_a_superuser_can_open_it_in_debug(self):
        self.login(self.superuser)

        response = self.client.get(reverse('components_gallery'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Badges de statut')

    def test_it_shows_every_status(self):
        self.login(self.superuser)

        response = self.client.get(reverse('components_gallery'))

        for label in (
            'En attente RH',
            'Chez le DG',
            'Approuvé',
            'Refusé (RH)',
            'Refusé (DG)',
            'Annulé',
        ):
            with self.subTest(label=label):
                self.assertContains(response, label)

    def test_it_needs_no_data(self):
        """It builds unsaved instances, so an empty database is fine."""
        LeaveRequest.objects.all().delete()
        Department.objects.all().delete()
        self.login(self.superuser)

        self.assertEqual(
            self.client.get(reverse('components_gallery')).status_code, 200
        )

    def test_hr_cannot_open_it(self):
        self.login(self.hr)

        self.assertEqual(
            self.client.get(reverse('components_gallery')).status_code, 404
        )

    def test_the_sidebar_offers_it_to_a_superuser(self):
        self.login(self.superuser)

        response = self.client.get(reverse('hr_dashboard'))

        self.assertContains(response, 'Composants')


@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
    DEBUG=False,
)
class GalleryIsClosedInProductionTests(LeaveTestCase):
    def test_even_a_superuser_gets_a_404(self):
        self.login(self.superuser)

        self.assertEqual(
            self.client.get(reverse('components_gallery')).status_code, 404
        )
