"""
Unlock an account locked out by django-axes.

A thin wrapper around axes' own `axes_reset_username`, kept in the
application so the unlock is written to the security log with the name of
whoever ran it.

    python manage.py unlock_account rh_dupont
    python manage.py unlock_account rh_dupont --ip 197.0.0.1
    python manage.py unlock_account --list
"""

import getpass
import logging
import socket

from django.core.management.base import BaseCommand, CommandError

security_logger = logging.getLogger('security')


class Command(BaseCommand):
    help = (
        "Débloquer un compte verrouillé après trop de tentatives de "
        "connexion échouées."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            'username',
            nargs='?',
            help="Nom d'utilisateur à débloquer.",
        )
        parser.add_argument(
            '--ip',
            dest='ip',
            default=None,
            help="Débloquer aussi cette adresse IP.",
        )
        parser.add_argument(
            '--list',
            action='store_true',
            dest='list_only',
            help="Lister les comptes actuellement verrouillés, sans rien changer.",
        )

    def handle(self, *args, **options):
        from axes.models import AccessAttempt
        from axes.utils import reset

        if options['list_only']:
            return self.list_attempts(AccessAttempt)

        username = options['username']
        if not username:
            raise CommandError(
                "Indiquez un nom d'utilisateur, ou utilisez --list pour voir "
                "les comptes verrouillés."
            )

        removed = reset(username=username)
        if options['ip']:
            removed += reset(ip=options['ip'])

        operator = f"{getpass.getuser()}@{socket.gethostname()}"
        security_logger.warning(
            "LOCKOUT_RESET username=%s ip=%s entries=%s by=%s (manage.py)",
            username,
            options['ip'] or '-',
            removed,
            operator,
        )

        if removed:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Compte « {username} » débloqué ({removed} tentative(s) "
                    f"effacée(s)). L'utilisateur peut se reconnecter."
                )
            )
        else:
            self.stdout.write(
                self.style.WARNING(
                    f"Aucune tentative enregistrée pour « {username} » : "
                    f"le compte n'était pas verrouillé."
                )
            )

    def list_attempts(self, AccessAttempt):
        attempts = AccessAttempt.objects.order_by('-attempt_time')
        if not attempts:
            self.stdout.write("Aucune tentative échouée enregistrée.")
            return

        self.stdout.write("Tentatives échouées enregistrées :")
        for attempt in attempts:
            self.stdout.write(
                f"  {attempt.username or '(inconnu)':<24} "
                f"{attempt.ip_address or '-':<16} "
                f"{attempt.failures_since_start or 0} échec(s)  "
                f"dernier : {attempt.attempt_time:%d/%m/%Y %H:%M}"
            )
        self.stdout.write(
            "\nPour débloquer : python manage.py unlock_account <nom>"
        )
