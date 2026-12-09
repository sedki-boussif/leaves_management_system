"""
Guards for the rules the design brief sets for templates:

    no inline style="" attributes
    no onclick=/onsubmit= attributes
    no browser confirm()
    no emoji — icons are Bootstrap Icons

These scan templates/ and fail with the file and line, so a new template
that breaks a rule is caught at once rather than in review.

Comments are stripped before scanning. The rules are about the markup
that reaches the browser, and the explanation of a rule naturally quotes
the thing it forbids — several templates say in a comment why they do not
use a style attribute, and that must not fail here.
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

#: {# … #}, {% comment %}…{% endcomment %} and <!-- … -->.
COMMENT_PATTERNS = [
    re.compile(r'\{#.*?#\}', re.DOTALL),
    re.compile(r'\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}', re.DOTALL),
    re.compile(r'<!--.*?-->', re.DOTALL),
]

#: Ranges that are emoji or pictographs. Deliberately NOT the arrow block
#: U+2190–U+21FF: the brief's own date format is "lun. 14 → sam. 19 déc.",
#: so → is required typography, not decoration. Likewise · — « » stay.
EMOJI = re.compile(
    '['
    '\U0001f000-\U0001faff'  # emoticons, pictographs, transport, symbols
    '☀-➿'  # misc symbols and dingbats: ✓ ✗ ⚠ ☀
    '⌀-⏿'  # misc technical: ⏳ ⌛ ⏰
    '⬀-⯿'  # arrows and shapes used as emoji: ⬆ ⭐
    '️'  # variation selector
    ']'
)

BANNED_ATTRIBUTES = [
    ('style="', 'un attribut style="" — utiliser une classe de app.css'),
    ("style='", "un attribut style='' — utiliser une classe de app.css"),
    ('onclick=', 'un attribut onclick= — utiliser data-* et app.js'),
    ('onsubmit=', 'un attribut onsubmit= — utiliser data-confirm'),
    ('onchange=', 'un attribut onchange= — utiliser app.js'),
    ('onload=', 'un attribut onload= — utiliser app.js'),
]


def template_files():
    root = Path(settings.BASE_DIR) / 'templates'
    return sorted(root.rglob('*.html'))


def strip_comments(source):
    """
    Blank out comments, keeping the line count so reported line numbers
    stay true.
    """
    for pattern in COMMENT_PATTERNS:
        source = pattern.sub(
            lambda match: re.sub(r'[^\n]', ' ', match.group(0)), source
        )
    return source


class TemplateRulesTests(SimpleTestCase):
    def offenders(self, check):
        """
        Run `check(line)` over every non-comment line of every template.

        Returns a list of 'path:line: message' strings.
        """
        found = []
        root = Path(settings.BASE_DIR)
        for path in template_files():
            source = strip_comments(path.read_text(encoding='utf-8'))
            for number, line in enumerate(source.splitlines(), start=1):
                message = check(line)
                if message:
                    found.append(
                        f'{path.relative_to(root)}:{number}: {message}'
                    )
        return found

    def test_there_are_templates_to_check(self):
        """A guard that scans nothing passes for the wrong reason."""
        self.assertGreater(len(template_files()), 15)

    def test_no_inline_style_or_event_attributes(self):
        def check(line):
            for needle, message in BANNED_ATTRIBUTES:
                if needle in line:
                    return message
            return None

        self.assertEqual(self.offenders(check), [])

    def test_no_browser_confirm(self):
        def check(line):
            if 'confirm(' in line:
                return (
                    'confirm() du navigateur — utiliser data-confirm et '
                    'components/confirm_dialog.html'
                )
            return None

        self.assertEqual(self.offenders(check), [])

    def test_no_emoji(self):
        def check(line):
            match = EMOJI.search(line)
            if match:
                return (
                    f'le caractère {match.group(0)!r} '
                    f'(U+{ord(match.group(0)):04X}) — utiliser une icône '
                    f'Bootstrap Icons'
                )
            return None

        self.assertEqual(self.offenders(check), [])

    def test_no_javascript_in_templates(self):
        """
        All behaviour lives in static/js/app.js. A <script> block in a
        template is how onclick= comes back in a different shape.
        """

        def check(line):
            stripped = line.strip().lower()
            if stripped.startswith('<script') and 'src=' not in stripped:
                return 'un bloc <script> — mettre le code dans app.js'
            return None

        self.assertEqual(self.offenders(check), [])

    def test_no_cdn_references(self):
        """Everything is self-hosted in static/ (brief)."""

        def check(line):
            lowered = line.lower()
            for needle in (
                'cdn.jsdelivr',
                'unpkg.com',
                'cdnjs.',
                'fonts.googleapis',
                'fonts.gstatic',
                'code.jquery',
            ):
                if needle in lowered:
                    return f'une ressource externe ({needle})'
            return None

        self.assertEqual(self.offenders(check), [])

    def test_the_arrow_in_a_date_range_is_allowed(self):
        """
        The brief's format is "lun. 14 → sam. 19 déc.", so U+2192 must
        pass the emoji guard. This pins that, so nobody widens the ranges
        and breaks every date range in the application.
        """
        self.assertIsNone(EMOJI.search('lun. 14 → sam. 19 déc.'))
        self.assertIsNone(EMOJI.search('Soumis → RH → DG'))

    def test_french_typography_is_allowed(self):
        for text in ('« Mes congés »', '5 j — ouvrables', 'a · b', '≥ 48 h'):
            with self.subTest(text=text):
                self.assertIsNone(EMOJI.search(text))

    def test_the_emoji_guard_catches_what_was_removed(self):
        """
        The characters this phase removed from the templates. If the
        ranges are ever narrowed, this fails.
        """
        for emoji in ('⏳', '✓', '✗', '📊', '📄', '👤', '⚠', '✅'):
            with self.subTest(emoji=emoji):
                self.assertIsNotNone(
                    EMOJI.search(emoji),
                    f'{emoji} (U+{ord(emoji):04X}) devrait être refusé',
                )

    def test_comments_are_stripped_before_scanning(self):
        source = (
            'line one\n'
            '{# a comment mentioning style="x" #}\n'
            '{% comment %}\nand confirm( here\n{% endcomment %}\n'
            '<!-- and onclick= here -->\n'
            'line last\n'
        )
        stripped = strip_comments(source)

        self.assertNotIn('style="', stripped)
        self.assertNotIn('confirm(', stripped)
        self.assertNotIn('onclick=', stripped)
        self.assertIn('line one', stripped)
        self.assertIn('line last', stripped)
        # Line numbers must survive, or the reported line is wrong.
        self.assertEqual(len(stripped.splitlines()), len(source.splitlines()))


class StaticAssetRulesTests(SimpleTestCase):
    """The assets themselves, rather than the templates that load them."""

    def static_dir(self):
        return Path(settings.BASE_DIR) / 'static'

    def test_the_theme_exists(self):
        self.assertTrue((self.static_dir() / 'css' / 'app.css').is_file())

    def test_htmx_is_self_hosted(self):
        self.assertTrue((self.static_dir() / 'js' / 'htmx.min.js').is_file())

    def test_inter_is_self_hosted_in_four_weights(self):
        fonts = self.static_dir() / 'fonts' / 'inter'
        for weight in ('Regular', 'Medium', 'SemiBold', 'Bold'):
            with self.subTest(weight=weight):
                self.assertTrue((fonts / f'Inter-{weight}.woff2').is_file())

    def test_the_font_licence_ships_with_the_font(self):
        licence = self.static_dir() / 'fonts' / 'inter' / 'OFL.txt'

        self.assertTrue(licence.is_file())
        self.assertIn(
            'SIL Open Font License', licence.read_text(encoding='utf-8')
        )

    def test_the_theme_declares_the_brand_tokens(self):
        css = (self.static_dir() / 'css' / 'app.css').read_text(
            encoding='utf-8'
        )

        for token in (
            '--brand: #1F3A8A',
            '--bg: #F4F6FA',
            '--pending-bg: #FEF3C7',
            '--approved-fg: #15803D',
            '--radius-md: 12px',
        ):
            with self.subTest(token=token):
                self.assertIn(token, css)

    def test_the_theme_has_no_external_url(self):
        css = (self.static_dir() / 'css' / 'app.css').read_text(
            encoding='utf-8'
        )

        self.assertNotIn('http://', css)
        self.assertNotIn('https://', css)

    def test_app_js_has_no_framework(self):
        js = (self.static_dir() / 'js' / 'app.js').read_text(encoding='utf-8')

        for framework in ('jQuery', 'React', 'Vue.', 'require('):
            with self.subTest(framework=framework):
                self.assertNotIn(framework, js)
