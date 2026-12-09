from datetime import date

from django.core.management.base import BaseCommand
from django.utils import timezone

from leave_management.models import Holiday


class Command(BaseCommand):
    help = 'Remplir automatiquement les jours fériés fixes de la Tunisie pour l\'année actuelle et les 2 prochaines années'

    def handle(self, *args, **options):
        current_year = timezone.localdate().year

        # Jours fériés fixes de la Tunisie (mois, jour, description)
        FIXED_HOLIDAYS = [
            (1, 1, "Jour de l'An"),
            (1, 14, "Jour de la Révolution"),
            (3, 20, "Fête de l'Indépendance"),
            (4, 9, "Jour des Martyrs"),
            (5, 1, "Fête du Travail"),
            (7, 25, "Fête de la République"),
            (8, 13, "Jour de la Femme"),
        ]

        # Créer pour l'année actuelle et les 2 prochaines années
        for year_offset in range(0, 3):  # Cette année + 2 de plus
            year = current_year + year_offset

            for month, day, description in FIXED_HOLIDAYS:
                holiday_date = date(year, month, day)

                # Vérifier si existe déjà
                if not Holiday.objects.filter(date=holiday_date).exists():
                    Holiday.objects.create(
                        date=holiday_date,
                        description=description,
                        is_recurring=True,
                        month=month,
                        day=day,
                    )
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'✅ Ajouté : {description} - {holiday_date}'
                        )
                    )
                else:
                    self.stdout.write(
                        f'⏭️  Existe déjà : {description} - {holiday_date}'
                    )

        self.stdout.write(
            self.style.SUCCESS(
                f'\n🎉 Jours fériés fixes de la Tunisie remplis pour {current_year}-{current_year + 2}'
            )
        )
