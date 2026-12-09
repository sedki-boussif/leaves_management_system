"""
Authentication events written to the `security` logger.

Django and django-axes already emit signals for every sign-in, failed
attempt and lockout; connecting to them keeps the logging out of the
views and catches the admin login too.
"""

import logging

from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

security_logger = logging.getLogger('security')


def client_ip(request):
    """
    Client address for a log line.

    Deliberately the same precedence the lockout uses
    (AXES_IPWARE_META_PRECEDENCE_ORDER): X-Real-IP, which nginx sets and
    a client cannot influence, then REMOTE_ADDR for running without a
    proxy. X-Forwarded-For is not consulted — a log line that records an
    address the visitor chose is worse than one that records none.
    """
    if request is None:
        return '-'

    return (
        request.META.get('HTTP_X_REAL_IP')
        or request.META.get('REMOTE_ADDR')
        or '-'
    )


@receiver(user_logged_in)
def log_login(sender, request, user, **kwargs):
    security_logger.info(
        "LOGIN_SUCCESS user=%s role=%s superuser=%s ip=%s",
        user.username,
        getattr(user, 'role', '-'),
        user.is_superuser,
        client_ip(request),
    )


@receiver(user_logged_out)
def log_logout(sender, request, user, **kwargs):
    security_logger.info(
        "LOGOUT user=%s ip=%s",
        getattr(user, 'username', '-'),
        client_ip(request),
    )


@receiver(user_login_failed)
def log_login_failed(sender, credentials, request=None, **kwargs):
    # Never log the password: `credentials` is already sanitised by
    # Django, but only the username is of any use here anyway.
    security_logger.warning(
        "LOGIN_FAILED user=%s ip=%s",
        credentials.get('username', '-'),
        client_ip(request),
    )


def log_lockout(sender, request=None, username=None, **kwargs):
    """
    Receiver for axes' user_locked_out.

    Defined at module level on purpose. As a closure inside
    connect_axes_signals() it was garbage-collected as soon as that
    function returned — Django holds signal receivers by weak reference —
    so the LOCKOUT line went missing from security.log, unpredictably and
    only sometimes. It is connected below with weak=False as well.
    """
    security_logger.warning(
        "LOCKOUT user=%s ip=%s",
        username or '-',
        client_ip(request),
    )


def connect_axes_signals():
    """
    Connect the lockout receiver to django-axes.

    Called from AppConfig.ready() so the import of axes happens after the
    app registry is populated.

    Does nothing when axes is not installed. Importing it unconditionally
    made the whole site fail to boot — with a Django traceback about an
    app_label — on any installation where `pip install -r
    requirements.txt` had not run yet. Brute-force protection is worth a
    missing-dependency warning, not a dead site.
    """
    from django.apps import apps

    if not apps.is_installed('axes'):
        security_logger.warning(
            "django-axes n'est pas installé : la protection contre les "
            "attaques par force brute est INACTIVE."
        )
        return

    from axes.signals import user_locked_out

    user_locked_out.connect(
        log_lockout,
        dispatch_uid='leave_management.locked_out',
        weak=False,
    )
