"""
Screenshot every page at 375 px and 1280 px for each role, and report
anything that looks broken.

    cd v3.0 && make shots          # into docs/design/screenshots/4a/
    SHOT_DIR=/tmp/x make shots     # somewhere else

Needs playwright (requirements-dev.txt) and a Chromium on the machine;
it drives the system one at /bin/chromium rather than downloading its
own, so there is no 150 MB browser to install.

Runs Django's own LiveServerTestCase-style server against a temporary
SQLite database seeded with realistic data, so the shots show a populated
interface rather than empty states everywhere.

Checks, per page and width:
  * horizontal scroll (scrollWidth > clientWidth) — the brief's hard rule
  * any element wider than the viewport
  * interactive elements shorter than 44 px
  * text clipped by its own box
"""

import json
import os
import sys
from datetime import timedelta
from pathlib import Path

# This lives in v3.0/scripts/, so put v3.0/ on the path and resolve the
# output directory against the repository rather than the shell's cwd.
PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
os.chdir(PROJECT)

import django  # noqa: E402

os.environ.setdefault(
    'DJANGO_SETTINGS_MODULE', 'leave_management_project.settings'
)
os.environ.setdefault('USE_SQLITE', 'True')
django.setup()

from django.contrib.staticfiles.testing import StaticLiveServerTestCase  # noqa: E402
from django.test.runner import DiscoverRunner  # noqa: E402
from django.test.utils import setup_test_environment, teardown_test_environment  # noqa: E402
from django.utils import timezone  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = os.environ.get(
    'SHOT_DIR', str(PROJECT.parent / 'docs' / 'design' / 'screenshots' / '4a')
)
WIDTHS = {'375': 375, '1280': 1280}

PAGES = {
    'employee': [
        ('accueil', '/etoile-formation-conge/employee/'),
        ('nouvelle-demande', '/etoile-formation-conge/submit-request/'),
        ('profil', '/etoile-formation-conge/profil/'),
        ('mot-de-passe', '/etoile-formation-conge/profil/mot-de-passe/'),
    ],
    'hr': [
        ('accueil', '/etoile-formation-conge/hr/'),
        ('employes', '/etoile-formation-conge/users/'),
        ('ajouter-employe', '/etoile-formation-conge/users/add/'),
        ('jours-feries', '/etoile-formation-conge/holidays/'),
        ('rapports', '/etoile-formation-conge/reports/'),
        ('examiner', None),  # filled in with a real request id
        ('solde', None),
        ('droit', None),
        ('modifier-employe', None),
    ],
    'ceo': [
        ('decisions', '/etoile-formation-conge/ceo/'),
        ('decider', None),
    ],
    'superuser': [
        ('accueil', '/etoile-formation-conge/hr/'),
        ('composants', '/etoile-formation-conge/composants/'),
    ],
}

AUDIT_JS = """
() => {
  const vw = window.innerWidth;
  const problems = [];

  const doc = document.documentElement;
  if (doc.scrollWidth > doc.clientWidth + 1) {
    problems.push(`page scrolls sideways: ${doc.scrollWidth} > ${doc.clientWidth}`);
  }

  const describe = (el) => {
    const id = el.id ? '#' + el.id : '';
    const cls = (el.className && typeof el.className === 'string')
      ? '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.')
      : '';
    const text = (el.textContent || '').trim().slice(0, 30);
    return `${el.tagName.toLowerCase()}${id}${cls}${text ? ` "${text}"` : ''}`;
  };

  // An element may legitimately be wider than the viewport when it sits
  // inside a box that scrolls horizontally — a wide table in its
  // .table-scroll is the intended design, not a defect. What matters is
  // that the PAGE does not scroll, which is checked above.
  const inScroller = (el) => {
    for (let p = el.parentElement; p; p = p.parentElement) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === 'auto' || ox === 'scroll' || ox === 'hidden') return true;
    }
    return false;
  };

  document.querySelectorAll('*').forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.width > vw + 1 && r.height > 0 && !inScroller(el)) {
      problems.push(`wider than the viewport (${Math.round(r.width)}px): ${describe(el)}`);
    }
  });

  document.querySelectorAll('a, button, input, select, textarea, [role=button]')
    .forEach((el) => {
      const r = el.getBoundingClientRect();
      if (r.height === 0 || r.width === 0) return;           // hidden
      if (el.closest('[hidden]') || el.closest('dialog')) return;
      // A checkbox or radio is not the tap target on its own: the label
      // wrapping it is. Measure whichever is taller.
      const label = el.closest('label');
      const height = label
        ? Math.max(r.height, label.getBoundingClientRect().height)
        : r.height;
      if (height < 44) {
        problems.push(`touch target ${Math.round(height)}px: ${describe(el)}`);
      }
    });

  document.querySelectorAll('td, th, .t-page, .t-section, .stat-card__value, .badge-status, .btn')
    .forEach((el) => {
      if (el.scrollWidth > el.clientWidth + 2 &&
          getComputedStyle(el).overflow !== 'visible') {
        problems.push(`text clipped: ${describe(el)}`);
      }
    });

  return [...new Set(problems)];
}
"""


class Shots(StaticLiveServerTestCase):
    """One test that drives the browser over every page."""

    @classmethod
    def seed(cls):
        from leave_management.models import (
            Department,
            Holiday,
            LeaveRequest,
            LeaveStatus,
            Role,
            User,
        )

        today = timezone.localdate()
        formation = Department.objects.create(name='Formation')
        Department.objects.create(name='Administration')

        def make(username, first, last, role, dept=None, entitlement=30):
            return User.objects.create_user(
                username=username,
                email=f'{username}@etoile-formation.tn',
                password='Tr3s-S3cret-2026!',
                first_name=first,
                last_name=last,
                role=role,
                department=dept,
                leave_entitlement=entitlement,
            )

        cls.hr_user = make('leila', 'Leila', 'Ben Salah', Role.HR, formation)
        cls.ceo_user = make('mohamed', 'Mohamed', 'Khelifi', Role.CEO)
        cls.employee = make(
            'sami', 'Sami', 'Trabelsi', Role.EMPLOYEE, formation
        )
        ines = make('ines', 'Ines', 'Gharbi', Role.EMPLOYEE, formation)
        karim = make('karim', 'Karim', 'Haddad', Role.EMPLOYEE, formation, 24)
        make('petit', 'Nadia', 'Mejri', Role.EMPLOYEE, formation, 2)

        cls.admin = User.objects.create_superuser(
            username='admin',
            email='admin@etoile-formation.tn',
            password='Tr3s-S3cret-2026!',
            first_name='Admin',
            last_name='Système',
        )

        Holiday.objects.create(
            date=today + timedelta(days=40),
            description="Jour de l'An",
            is_recurring=True,
        )
        Holiday.objects.create(
            date=today + timedelta(days=55),
            description='Fête de la Révolution',
        )

        # A pending request, waiting long enough to be flagged.
        cls.pending = LeaveRequest.objects.create(
            user=cls.employee,
            start_date=today + timedelta(days=14),
            end_date=today + timedelta(days=19),
            number_of_days=6,
            status=LeaveStatus.PENDING,
            reason='Congé annuel en famille',
        )
        LeaveRequest.objects.filter(pk=cls.pending.pk).update(
            submitted_at=timezone.now() - timedelta(days=3)
        )

        # One with the DG, carrying a long HR opinion.
        cls.at_ceo = LeaveRequest.objects.create(
            user=ines,
            start_date=today + timedelta(days=21),
            end_date=today + timedelta(days=23),
            number_of_days=3,
            status=LeaveStatus.HR_APPROVED,
            hr_reviewed_by=cls.hr_user,
            hr_reviewed_at=timezone.now() - timedelta(days=2),
            hr_notes=(
                "Équipe couverte sur la période : Karim est présent et "
                "reprend les sessions du jeudi. Aucun conflit avec les "
                "formations planifiées."
            ),
            reason='Mariage dans la famille',
        )

        # Approved, refused and cancelled, so every badge appears.
        LeaveRequest.objects.create(
            user=cls.employee,
            start_date=today - timedelta(days=30),
            end_date=today - timedelta(days=26),
            number_of_days=5,
            status=LeaveStatus.APPROVED,
            hr_reviewed_by=cls.hr_user,
            ceo_decision_by=cls.ceo_user,
            ceo_decision_at=timezone.now() - timedelta(days=28),
            ceo_notes='Bon congé.',
        )
        LeaveRequest.objects.create(
            user=karim,
            start_date=today - timedelta(days=10),
            end_date=today - timedelta(days=8),
            number_of_days=3,
            status=LeaveStatus.REJECTED_BY_HR,
            hr_reviewed_by=cls.hr_user,
            hr_notes='Période de forte activité : trois sessions à animer.',
        )
        LeaveRequest.objects.create(
            user=cls.employee,
            start_date=today + timedelta(days=60),
            end_date=today + timedelta(days=62),
            number_of_days=3,
            status=LeaveStatus.CANCELLED,
        )
        # Someone away today, for the HR dashboard.
        LeaveRequest.objects.create(
            user=karim,
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=2),
            number_of_days=4,
            status=LeaveStatus.APPROVED,
            hr_reviewed_by=cls.hr_user,
            ceo_decision_by=cls.ceo_user,
        )
        # A future approved one, for "Congés à venir".
        LeaveRequest.objects.create(
            user=ines,
            start_date=today + timedelta(days=19),
            end_date=today + timedelta(days=21),
            number_of_days=3,
            status=LeaveStatus.APPROVED,
            hr_reviewed_by=cls.hr_user,
            ceo_decision_by=cls.ceo_user,
        )
        cls.employee_id = cls.employee.pk

    def test_shots(self):
        self.seed()

        PAGES['hr'][5] = (
            'examiner',
            f'/etoile-formation-conge/hr/review/{self.pending.pk}/',
        )
        PAGES['hr'][6] = (
            'solde',
            f'/etoile-formation-conge/adjust-balance/{self.employee_id}/',
        )
        PAGES['hr'][7] = (
            'droit',
            f'/etoile-formation-conge/adjust-entitlement/{self.employee_id}/',
        )
        PAGES['hr'][8] = (
            'modifier-employe',
            f'/etoile-formation-conge/users/edit/{self.employee_id}/',
        )
        PAGES['ceo'][1] = (
            'decider',
            f'/etoile-formation-conge/ceo/review/{self.at_ceo.pk}/',
        )

        accounts = {
            'employee': 'sami',
            'hr': 'leila',
            'ceo': 'mohamed',
            'superuser': 'admin',
        }

        report = {}
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=os.environ.get('CHROMIUM', '/bin/chromium'),
                args=['--no-sandbox'],
            )
            for role, pages in PAGES.items():
                for label, width in WIDTHS.items():
                    context = browser.new_context(
                        viewport={'width': width, 'height': 900},
                        device_scale_factor=1,
                        locale='fr-FR',
                    )
                    page = context.new_page()

                    # Sign in through the real form.
                    page.goto(
                        f'{self.live_server_url}/etoile-formation-conge/login/'
                    )
                    page.fill('#id_username', accounts[role])
                    page.fill('#id_password', 'Tr3s-S3cret-2026!')
                    page.click('button[type=submit]')
                    page.wait_for_load_state('networkidle')

                    # The login page itself, once per width.
                    if role == 'employee':
                        login = context.new_page()
                        login.goto(
                            f'{self.live_server_url}/etoile-formation-conge/login/'
                        )
                        login.wait_for_load_state('networkidle')
                        login.screenshot(
                            path=f'{OUT}/login-{label}.png', full_page=True
                        )
                        report[f'login @{label}'] = login.evaluate(AUDIT_JS)
                        login.close()

                    for name, path in pages:
                        page.goto(f'{self.live_server_url}{path}')
                        page.wait_for_load_state('networkidle')
                        page.screenshot(
                            path=f'{OUT}/{role}-{name}-{label}.png',
                            full_page=True,
                        )
                        # Chromium's full-page capture draws position:fixed
                        # elements at the current scroll offset, which puts
                        # the phone bottom bar in the middle of a long
                        # page. A viewport shot shows it where a user sees
                        # it.
                        if width < 768:
                            page.screenshot(
                                path=f'{OUT}/{role}-{name}-{label}-viewport.png'
                            )
                        report[f'{role}/{name} @{label}'] = page.evaluate(
                            AUDIT_JS
                        )

                    context.close()
            browser.close()

        with open(f'{OUT}/audit.json', 'w', encoding='utf-8') as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)

        bad = {k: v for k, v in report.items() if v}
        print(f'\n=== {len(report)} screenshots, {len(bad)} with findings ===')
        for key, problems in sorted(bad.items()):
            print(f'\n{key}')
            for problem in problems:
                print(f'    {problem}')


if __name__ == '__main__':
    setup_test_environment()
    runner = DiscoverRunner(verbosity=0, interactive=False)
    old = runner.setup_databases()
    try:
        import unittest

        suite = unittest.TestLoader().loadTestsFromName(
            '__main__.Shots.test_shots'
        )
        result = unittest.TextTestRunner(verbosity=0).run(suite)
        sys.exit(0 if result.wasSuccessful() else 1)
    finally:
        runner.teardown_databases(old)
        teardown_test_environment()
