"""
The branded 403, 404 and 500 pages.

The 500 page is the delicate one: Django renders it with a bare Context
when something has already gone wrong, very often the database. It must
therefore need nothing — no context processors, no queries, no static
manifest — because an exception raised while rendering the error page
turns a 500 into a blank response.
"""

from django.template import Context
from django.template.loader import get_template
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from .base import FAST_HASHERS, PLAIN_STATIC, LeaveTestCase


class ServerErrorPageTests(SimpleTestCase):
    """500.html, rendered the way Django's handler500 renders it."""

    def render(self):
        # Context(), not RequestContext: exactly what Django passes.
        return get_template('500.html').template.render(Context({}))

    def test_it_renders_with_no_context_at_all(self):
        body = self.render()

        self.assertIn('500', body)
        self.assertIn('Une erreur est survenue', body)

    def test_it_is_branded(self):
        self.assertIn('ÉF', self.render())

    def test_it_is_in_french(self):
        body = self.render()

        self.assertIn('lang="fr"', body)
        self.assertIn("Retour à l'accueil", body)

    def test_it_leaves_nothing_unresolved(self):
        body = self.render()

        self.assertNotIn('{%', body)
        self.assertNotIn('{{', body)

    def test_it_contains_no_template_syntax_in_the_source(self):
        """
        Not even in a comment: Django parses tags inside HTML comments,
        so a tag named in the explanation would break the file.
        """
        from pathlib import Path

        from django.conf import settings

        source = (
            Path(settings.BASE_DIR) / 'templates' / '500.html'
        ).read_text(encoding='utf-8')

        self.assertNotIn('{%', source)
        self.assertNotIn('{{', source)

    def test_it_does_not_extend_the_shell(self):
        """
        base.html needs the navigation context processor, which needs the
        database — the thing that is usually broken. Checked on the
        compiled template rather than by grepping the source, so the word
        "extends" in a comment does not fool it.
        """
        from django.template.loader_tags import ExtendsNode

        compiled = get_template('500.html').template

        self.assertEqual(compiled.nodelist.get_nodes_by_type(ExtendsNode), [])

    def test_it_pulls_in_no_template_tag_library(self):
        from django.template.defaulttags import LoadNode

        compiled = get_template('500.html').template

        self.assertEqual(compiled.nodelist.get_nodes_by_type(LoadNode), [])

    def test_it_links_to_the_site_root(self):
        self.assertIn('/etoile-formation-conge/', self.render())

    def test_its_touch_target_is_large_enough(self):
        self.assertIn('min-height: 44px', self.render())


@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
)
class NotFoundPageTests(LeaveTestCase):
    def test_a_signed_in_user_gets_the_branded_404(self):
        self.login(self.employee)

        response = self.client.get(
            '/etoile-formation-conge/cette-page-nexiste-pas/'
        )

        self.assertEqual(response.status_code, 404)

    def test_the_template_renders_inside_the_shell(self):
        self.login(self.employee)
        from django.template.loader import render_to_string

        body = render_to_string(
            '404.html', request=self.client.request().wsgi_request
        )

        self.assertIn('404', body)
        self.assertIn("Cette page n'existe pas", body)

    def test_a_missing_leave_request_is_a_404(self):
        """The real path to it: an id that is gone or somebody else's."""
        self.login(self.employee)

        response = self.client.post(
            reverse('cancel_leave_request', args=[999999])
        )

        self.assertEqual(response.status_code, 404)


@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
)
class ForbiddenPageTests(LeaveTestCase):
    def test_the_template_renders(self):
        from django.template.loader import render_to_string

        self.login(self.employee)
        body = render_to_string(
            '403.html', request=self.client.request().wsgi_request
        )

        self.assertIn('403', body)
        self.assertIn("Vous n'avez pas accès à cette page", body)

    def test_it_offers_a_way_back(self):
        from django.template.loader import render_to_string

        self.login(self.employee)
        body = render_to_string(
            '403.html', request=self.client.request().wsgi_request
        )

        self.assertIn(reverse('dashboard'), body)


@override_settings(
    STORAGES=PLAIN_STATIC,
    PASSWORD_HASHERS=FAST_HASHERS,
    SECURE_SSL_REDIRECT=False,
)
class LoginPageTests(LeaveTestCase):
    def test_it_uses_the_new_design(self):
        response = self.client.get(reverse('login'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'auth-card')
        self.assertContains(response, 'css/app.css')

    def test_it_is_branded(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, 'ÉF')
        self.assertContains(response, 'Étoile Formation')

    def test_it_mentions_the_lockout_as_a_friendly_notice(self):
        """The brief: the phase 1 lockout rule, said before it bites."""
        response = self.client.get(reverse('login'))

        self.assertContains(response, '5 tentatives')
        self.assertContains(response, '30 minutes')
        self.assertContains(response, 'RH')

    def test_it_does_not_draw_the_navigation(self):
        """There is no user yet, and no badge counts to compute."""
        response = self.client.get(reverse('login'))

        self.assertNotContains(response, 'app-sidebar')
        self.assertNotContains(response, 'app-bottombar')

    def test_a_wrong_password_does_not_say_which_field_was_wrong(self):
        response = self.client.post(
            reverse('login'),
            {'username': self.employee.username, 'password': 'faux'},
        )

        self.assertContains(
            response, "Nom d'utilisateur ou mot de passe incorrect."
        )

    def test_the_fields_carry_autocomplete_hints(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, 'autocomplete="username"')
        self.assertContains(response, 'autocomplete="current-password"')

    def test_a_next_parameter_survives_the_form(self):
        """Needed by the DG's e-mail deep links in 4d."""
        target = reverse('ceo_dashboard')

        response = self.client.get(f'{reverse("login")}?next={target}')

        self.assertContains(response, f'value="{target}"')
