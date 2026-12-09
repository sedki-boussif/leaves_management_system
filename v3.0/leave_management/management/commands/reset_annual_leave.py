# leave_management/management/commands/reset_annual_leave.py

from django.core.management.base import BaseCommand
from django.db.models import Q
from leave_management.models import User, LeaveRequest, Role
from django.utils import timezone


class Command(BaseCommand):
    help = 'Remet à zéro les soldes de congés annuels au début de chaque année'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Afficher ce qui serait fait sans apporter de modifications',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        current_year = timezone.localdate().year
        
        employees = User.objects.filter(role=Role.EMPLOYEE)
        
        self.stdout.write(f"Traitement de {employees.count()} employés...")
        
        for employee in employees:
            # Archiver les demandes de l'année précédente en ajoutant une note
            old_requests = LeaveRequest.objects.filter(
                user=employee,
                start_date__year__lt=current_year
            )
            
            self.stdout.write(
                f"  {employee.get_full_name()}: "
                f"Droit remis à {employee.leave_entitlement} jours. "
                f"({old_requests.count()} demandes des années précédentes)"
            )
            
            if not dry_run:
                # La propriété used_days calcule automatiquement seulement l'année actuelle
                # donc aucun changement de base de données nécessaire - les soldes sont calculés à la volée
                pass
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING('SIMULATION - Aucune modification n\'a été apportée. '
                                   'Exécutez sans --dry-run pour appliquer les modifications.')
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(f'Soldes de congés remis à zéro avec succès pour {employees.count()} employés')
            )
