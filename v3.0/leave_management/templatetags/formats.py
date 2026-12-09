"""
French date, duration and day-count formats, per the design brief.

Dates in lists read `lun. 15 déc.`; a range reads `lun. 14 → sam. 19 déc.`
with the year added only when it is not the current one. Waiting time reads
`depuis 3 jours` and is flagged from 48 hours. Day counts always carry their
unit: `5 j ouvrables`.

Everything that needs "today" or "now" uses timezone.localdate() /
timezone.now(): the server runs in UTC and the company works in
Africa/Tunis, so near midnight the two disagree by a day.

The month names are written out here rather than taken from Django's
locale, because the brief specifies this exact abbreviated form (`déc.`,
not `déc` or `décembre`) and the weekday abbreviations with a full stop.
"""

from datetime import date, datetime, timedelta

from django import template
from django.utils import timezone

register = template.Library()

#: Monday-first, matching date.weekday().
WEEKDAYS_SHORT = ['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.']

#: Indexed by month number, so index 0 is unused.
MONTHS_SHORT = [
    '',
    'janv.',
    'févr.',
    'mars',
    'avr.',
    'mai',
    'juin',
    'juil.',
    'août',
    'sept.',
    'oct.',
    'nov.',
    'déc.',
]

MONTHS_LONG = [
    '',
    'janvier',
    'février',
    'mars',
    'avril',
    'mai',
    'juin',
    'juillet',
    'août',
    'septembre',
    'octobre',
    'novembre',
    'décembre',
]

#: A request waiting this long or longer is flagged (brief: 48 hours).
WAITING_ALERT_HOURS = 48


def _as_date(value):
    """A date from a date, a datetime or None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return (
            timezone.localdate(value)
            if timezone.is_aware(value)
            else value.date()
        )
    if isinstance(value, date):
        return value
    return None


@register.filter
def short_date(value):
    """`lun. 15 déc.` — a date in a list."""
    moment = _as_date(value)
    if moment is None:
        return ''
    return (
        f'{WEEKDAYS_SHORT[moment.weekday()]} {moment.day} '
        f'{MONTHS_SHORT[moment.month]}'
    )


@register.filter
def short_date_year(value):
    """`lun. 15 déc. 2027` — a date whose year matters."""
    moment = _as_date(value)
    if moment is None:
        return ''
    return f'{short_date(moment)} {moment.year}'


@register.filter
def long_date(value):
    """`mercredi 9 décembre 2026` — a page subtitle."""
    moment = _as_date(value)
    if moment is None:
        return ''
    weekday = [
        'lundi',
        'mardi',
        'mercredi',
        'jeudi',
        'vendredi',
        'samedi',
        'dimanche',
    ][moment.weekday()]
    return f'{weekday} {moment.day} {MONTHS_LONG[moment.month]} {moment.year}'


@register.filter
def month_year(value):
    """`Décembre 2026` — the heading above a month grid."""
    moment = _as_date(value)
    if moment is None:
        return ''
    name = MONTHS_LONG[moment.month]
    return f'{name[0].upper()}{name[1:]} {moment.year}'


@register.filter
def form_date(value):
    """`15/12/2026` — a date in a form field (brief)."""
    moment = _as_date(value)
    if moment is None:
        return ''
    return f'{moment.day:02d}/{moment.month:02d}/{moment.year}'


@register.simple_tag
def date_range(start, end):
    """
    `lun. 14 → sam. 19 déc.`

    The month is written once when both ends share it, and the year is
    added only when it is not the current one — so an ordinary request
    this year stays short, and one that crosses into next year says so.
    A single-day range is just that day.
    """
    first = _as_date(start)
    last = _as_date(end)

    if first is None and last is None:
        return ''
    if first is None:
        return short_date(last)
    if last is None:
        return short_date(first)

    this_year = timezone.localdate().year
    show_year = first.year != this_year or last.year != this_year

    if first == last:
        return short_date_year(first) if show_year else short_date(first)

    if first.year != last.year:
        # Across a year boundary both ends need their year.
        return f'{short_date_year(first)} → {short_date_year(last)}'

    if first.month == last.month:
        # Same month: name it once, at the end.
        left = f'{WEEKDAYS_SHORT[first.weekday()]} {first.day}'
    else:
        left = short_date(first)

    right = short_date_year(last) if show_year else short_date(last)
    return f'{left} → {right}'


@register.filter
def waiting_since(value):
    """
    `depuis 5 h`, `depuis 1 jour`, `depuis 3 jours`.

    Below an hour it reads `à l'instant`: "depuis 0 h" would be odd on a
    request submitted a minute ago.
    """
    if value is None:
        return ''
    if not isinstance(value, datetime):
        return ''

    moment = value if timezone.is_aware(value) else timezone.make_aware(value)
    elapsed = timezone.now() - moment

    if elapsed < timedelta(0):
        return "à l'instant"

    hours = int(elapsed.total_seconds() // 3600)
    if hours < 1:
        return "à l'instant"
    if hours < 24:
        return f'depuis {hours} h'

    days = elapsed.days
    return f'depuis {days} jour' + ('s' if days > 1 else '')


@register.filter
def waiting_is_late(value):
    """True once something has waited WAITING_ALERT_HOURS or more."""
    if not isinstance(value, datetime):
        return False
    moment = value if timezone.is_aware(value) else timezone.make_aware(value)
    return (timezone.now() - moment) >= timedelta(hours=WAITING_ALERT_HOURS)


@register.filter
def working_days(value):
    """`5 j ouvrables`, `1 j ouvrable` — a day count with its unit."""
    if value is None:
        return ''
    try:
        count = int(value)
    except (TypeError, ValueError):
        return ''
    return f'{count} j ouvrable' + ('s' if abs(count) > 1 else '')


@register.filter
def days(value):
    """`13 j` — a balance, where "ouvrables" would be noise."""
    if value is None:
        return ''
    try:
        count = int(value)
    except (TypeError, ValueError):
        return ''
    return f'{count} j'


@register.filter
def full_days(value):
    """`18 jours`, `1 jour` — a number that stands alone in a sentence."""
    if value is None:
        return ''
    try:
        count = int(value)
    except (TypeError, ValueError):
        return ''
    return f'{count} jour' + ('s' if abs(count) > 1 else '')


@register.filter
def initials(user):
    """
    `SB` for an avatar.

    Takes a user, or a name that has already been rendered — the team
    planning builds its rows without model instances on purpose, so that
    a template cannot print a colleague's leave reason, and still wants
    an avatar.

    Falls back to the username's first two letters when a user has no
    name on file, which happens for accounts created before the name
    fields were required.
    """
    if user is None:
        return '?'

    if isinstance(user, str):
        parts = user.split()
        if not parts:
            return '?'
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][:1] + parts[-1][:1]).upper()

    first = (getattr(user, 'first_name', '') or '').strip()
    last = (getattr(user, 'last_name', '') or '').strip()

    if first or last:
        return ((first[:1] + last[:1]) or '?').upper()

    username = (getattr(user, 'username', '') or '').strip()
    return (username[:2] or '?').upper()


@register.filter
def days_until(value):
    """
    `dans 19 jours`, `demain`, `aujourd'hui` — how far off a date is.

    Used for "Prochain congé". A date in the past returns '' rather than
    a negative count: the caller should not be showing it at all.
    """
    moment = _as_date(value)
    if moment is None:
        return ''

    delta = (moment - timezone.localdate()).days
    if delta < 0:
        return ''
    if delta == 0:
        return "aujourd'hui"
    if delta == 1:
        return 'demain'
    return f'dans {delta} jours'
