"""
The menus, in one place.

Every entry in the sidebar, the phone bottom bar and the user menu is
defined here once. A view never builds navigation, and a template never
decides who sees what: the context processor calls `menu_for(user)` and the
shell renders whatever comes back.

Adding an entry when its page exists is one line in one of the ROLE
functions below.

Deliberately absent, because their pages are built in later phases and a
menu entry pointing nowhere is worse than no entry:

    Journal d'activité   4c
    Vue d'ensemble       4d

"Planning d'équipe" is in the employee menu from 4b, where the page is
built. The RH and DG menus gain it in 4c and 4d with the rest of their
redesign, even though the page and its role check already exist.

Badge counts cost a fixed three queries for the whole menu regardless of
role, team size or how many requests exist — see `badge_counts`, and the
assertNumQueries test in tests/test_navigation.py.
"""

from dataclasses import dataclass, field

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from ..models import LeaveRequest, LeaveStatus, Role


@dataclass(frozen=True)
class MenuItem:
    """
    One navigation entry.

    `url_name` is resolved here rather than in the template so a typo is
    an error at request time in one place, not a silently broken link.

    `badge` is None when there is nothing to show; a zero count is not
    worth a badge. `badge_tone` is '', 'todo' or 'alert' and maps to a
    CSS modifier.

    `bottom` marks the entries that also appear in the phone bottom bar,
    in the order the brief's layout table gives.
    """

    label: str
    url_name: str
    icon: str
    badge: int | None = None
    badge_tone: str = ''
    bottom: bool = False
    bottom_label: str = ''
    section: str = ''

    @property
    def url(self):
        return reverse(self.url_name)

    @property
    def short_label(self):
        """The bottom bar is narrow: 'Demander' rather than 'Nouvelle demande'."""
        return self.bottom_label or self.label


@dataclass
class Menu:
    """What the shell needs to draw the navigation for one user."""

    items: list[MenuItem] = field(default_factory=list)
    personal: list[MenuItem] = field(default_factory=list)

    @property
    def all_items(self):
        return [*self.items, *self.personal]

    @property
    def bottom_items(self):
        """The phone bottom bar, in the brief's order, at most four."""
        return [item for item in self.all_items if item.bottom][:4]


def badge_counts(user):
    """
    Every number any menu might show, in three queries.

    One grouped aggregate over leave_requests covers both queues, one
    counts who is off today, and one counts negative balances. They are
    computed for whoever asks rather than per role, because the cost is
    the same and it keeps this function's query count constant — which is
    what the test asserts.
    """
    today = timezone.localdate()

    # 1. the two queues, in one pass
    queues = LeaveRequest.objects.aggregate(
        waiting_hr=Count('pk', filter=Q(status=LeaveStatus.PENDING)),
        waiting_ceo=Count('pk', filter=Q(status=LeaveStatus.HR_APPROVED)),
    )

    # 2. who is away today
    away_today = LeaveRequest.objects.filter(
        status=LeaveStatus.APPROVED,
        start_date__lte=today,
        end_date__gte=today,
        user__is_superuser=False,
    ).count()

    # 3. negative balances, in the database rather than per employee
    negative_balances = _negative_balance_count(today.year)

    return {
        'waiting_hr': queues['waiting_hr'] or 0,
        'waiting_ceo': queues['waiting_ceo'] or 0,
        'away_today': away_today,
        'negative_balances': negative_balances,
    }


def _negative_balance_count(year):
    """
    How many employees have used more than they are entitled to.

    One query: the entitlement and the adjustments come from the user and
    adjustment tables, and the days used from the approved requests of the
    year. It sums number_of_days rather than going through
    services.balance, because that would be a query per employee and this
    number only drives a badge — the exact year-split of a leave that
    straddles 31 December does not change whether a balance is negative
    except in a tie, and the Employés page shows the precise figure.
    """
    from django.db.models import F, IntegerField, Sum, Value
    from django.db.models.functions import Coalesce

    from . import people

    return (
        people.employees()
        .annotate(
            used=Coalesce(
                Sum(
                    'leave_requests__number_of_days',
                    filter=Q(
                        leave_requests__status=LeaveStatus.APPROVED,
                        leave_requests__start_date__year=year,
                    ),
                ),
                Value(0),
                output_field=IntegerField(),
            ),
            adjusted=Coalesce(
                Sum(
                    'leave_adjustments__days',
                    filter=Q(leave_adjustments__year=year),
                ),
                Value(0),
                output_field=IntegerField(),
            ),
        )
        .filter(used__gt=F('leave_entitlement') + F('adjusted'))
        .count()
    )


def _personal_items():
    """
    "Mes congés" — everyone takes leave, including HR and the DG (brief).

    Both entries are @login_required only, so every role reaches them;
    they show that user's own leave.
    """
    return [
        MenuItem(
            label='Nouvelle demande',
            url_name='submit_leave_request',
            icon='plus-circle',
            section='MES CONGÉS',
        ),
        MenuItem(
            label='Mes demandes',
            url_name='my_requests',
            icon='list-ul',
            section='MES CONGÉS',
        ),
    ]


def _employee_menu():
    """No badges: an employee has no queue to watch (brief)."""
    return Menu(
        items=[
            MenuItem(
                label='Accueil',
                url_name='employee_dashboard',
                icon='house-door',
                bottom=True,
            ),
            MenuItem(
                label='Nouvelle demande',
                url_name='submit_leave_request',
                icon='plus-circle',
                bottom=True,
                bottom_label='Demander',
            ),
            MenuItem(
                label='Mes demandes',
                url_name='my_requests',
                icon='list-ul',
                bottom=True,
            ),
            MenuItem(
                label="Planning d'équipe",
                url_name='team_planning',
                icon='calendar3',
                bottom=True,
                bottom_label='Planning',
            ),
        ],
    )


def _hr_menu(counts):
    waiting = counts['waiting_hr']
    negative = counts['negative_balances']

    return Menu(
        items=[
            MenuItem(
                label='Accueil',
                url_name='hr_dashboard',
                icon='house-door',
                badge=waiting or None,
                badge_tone='todo',
                bottom=True,
                bottom_label='À traiter',
            ),
            MenuItem(
                label='Employés et soldes',
                url_name='manage_users',
                icon='people',
                badge=negative or None,
                badge_tone='alert',
                bottom=True,
                bottom_label='Employés',
            ),
            MenuItem(
                label='Jours fériés',
                url_name='manage_holidays',
                icon='calendar3',
            ),
            MenuItem(
                label='Rapports',
                url_name='reports_page',
                icon='file-earmark-text',
            ),
        ],
        personal=_personal_items(),
    )


def _ceo_menu(counts):
    waiting = counts['waiting_ceo']

    return Menu(
        items=[
            MenuItem(
                label='Décisions',
                url_name='ceo_dashboard',
                icon='check2-square',
                badge=waiting or None,
                badge_tone='todo',
                bottom=True,
                bottom_label='Décisions',
            ),
            MenuItem(
                label='Employés et soldes',
                url_name='manage_users',
                icon='people',
                bottom=True,
                bottom_label='Employés',
            ),
            MenuItem(
                label='Jours fériés',
                url_name='manage_holidays',
                icon='calendar3',
            ),
            MenuItem(
                label='Rapports',
                url_name='reports_page',
                icon='file-earmark-text',
            ),
        ],
        personal=_personal_items(),
    )


def menu_for(user):
    """
    The menu for `user`.

    A superuser gets the HR menu, which is what the brief says and what
    role_required already allows: `createsuperuser` leaves the account
    with role EMPLOYEE, so without this the administrator would see an
    employee's two entries.
    """
    if user is None or not user.is_authenticated:
        return Menu()

    # Employees never see a count, so they never pay for one.
    if not user.is_superuser and user.role == Role.EMPLOYEE:
        return _employee_menu()

    counts = badge_counts(user)

    if user.is_superuser or user.role == Role.HR:
        return _hr_menu(counts)
    if user.role == Role.CEO:
        return _ceo_menu(counts)

    return _employee_menu()


def user_menu_items():
    """The avatar menu: the same three entries for everyone (brief)."""
    return [
        MenuItem(label='Mon profil', url_name='profile', icon='person-circle'),
        MenuItem(
            label='Changer mon mot de passe',
            url_name='password_change',
            icon='key',
        ),
    ]


def role_label(user):
    """What to show under the name in the user card."""
    if user is None or not user.is_authenticated:
        return ''
    if user.is_superuser:
        return 'Administrateur'
    return {
        Role.HR: 'Ressources humaines',
        Role.CEO: 'Direction générale',
        Role.EMPLOYEE: 'Employé',
    }.get(user.role, '')
