"""
Two-tier brute-force lockout for django-axes.

    (username, IP address)   AXES_FAILURE_LIMIT          (5)
    username alone           AXES_USERNAME_FAILURE_LIMIT (20)

The pair is the everyday rule: five wrong passwords from one machine and
that person is locked there for the cool-off, while a colleague on the
same office address and the same person on another machine are both
untouched.

The pair alone cannot see an attacker spreading guesses across many
addresses — a botnet, or simply a rotating VPN — who gets five free
guesses per address for ever. The username tier closes that: once one
username has collected AXES_USERNAME_FAILURE_LIMIT failures across every
address within the cool-off window, it is locked everywhere.

Why a callable rather than
``AXES_LOCKOUT_PARAMETERS = [['username', 'ip_address'], 'username']``:
AXES_FAILURE_LIMIT is a single number shared by every parameter group,
and axes locks when the WORST group reaches it. Listing 'username'
unconditionally would therefore lock on the name after five attempts,
which is the weakness the pair exists to avoid — anyone who knew a
username could lock its owner out at will. Adding the group only once
the wider threshold is already reached is what gives the two tiers
different limits.

This changes nothing about what axes stores. AccessAttempt rows are
always keyed on (username, ip_address, user_agent) whatever these
parameters say; the parameters only decide which rows are added up when
axes asks whether a client is still allowed in.
"""

import logging

from django.conf import settings

logger = logging.getLogger(__name__)

#: The everyday rule. Also the fallback whenever anything below is
#: uncertain: it is the tier that must never stop working.
PAIR_ONLY = [['username', 'ip_address']]

#: With the wider tier engaged as well.
PAIR_AND_USERNAME = [['username', 'ip_address'], 'username']


def lockout_parameters(request_or_attempt, credentials=None):
    """
    Decide which lockout parameter groups axes should evaluate.

    Called by axes on every authentication attempt, and also while it
    builds its log lines, so `request_or_attempt` is sometimes an
    HttpRequest and sometimes an AccessAttempt row.

    Any failure here falls back to the (username, IP) tier. A mistake in
    this function must weaken the second net, never break logging in.
    """
    limit = getattr(settings, 'AXES_USERNAME_FAILURE_LIMIT', 0)
    if not limit or limit <= 0:
        return PAIR_ONLY

    try:
        username = _username_of(request_or_attempt, credentials)
        if not username:
            return PAIR_ONLY

        if _recent_failures_for_username(username) >= limit:
            return PAIR_AND_USERNAME
    except Exception:
        logger.exception(
            "Échec du calcul des paramètres de verrouillage ; "
            "repli sur le verrouillage (utilisateur + IP) seul."
        )

    return PAIR_ONLY


def _username_of(request_or_attempt, credentials):
    """The username being attempted, from a request or an AccessAttempt."""
    from axes.helpers import get_client_username
    from axes.models import AccessBase

    if isinstance(request_or_attempt, AccessBase):
        return request_or_attempt.username

    return get_client_username(request_or_attempt, credentials)


def _recent_failures_for_username(username):
    """
    Failed attempts recorded for `username` across every address, within
    the cool-off window.

    Attempts older than the cool-off are ignored, so the tier tracks a
    burst of guessing rather than a year of occasional typos.
    """
    from django.db.models import Sum

    from axes.attempts import get_cool_off_threshold
    from axes.models import AccessAttempt

    attempts = AccessAttempt.objects.filter(username=username)

    if settings.AXES_COOLOFF_TIME is not None:
        attempts = attempts.filter(attempt_time__gte=get_cool_off_threshold())

    return attempts.aggregate(
        total=Sum('failures_since_start')
    )['total'] or 0
