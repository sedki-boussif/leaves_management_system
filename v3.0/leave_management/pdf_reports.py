# leave_management/pdf_reports.py

from collections import defaultdict
from datetime import date
from io import BytesIO

from django.db.models import Count, Sum
from django.db.models.functions import ExtractMonth
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# No chart library is imported here on purpose. matplotlib was imported
# at module level — and so loaded into every gunicorn worker at startup,
# some 50 MB of it — while nothing in this file ever called it: no
# figure, no savefig, no plt. If charts are added later, import
# matplotlib inside the function that draws them so the cost falls on
# the one request that needs it.
from .models import (
    Holiday,
    LeaveAdjustment,
    LeaveRequest,
    LeaveStatus,
    Role,
)
from .services import people
from .services.balance import (
    balances_for,
    holidays_in_range,
    requests_overlapping_year,
    total_working_days_in_year,
    working_days_in_year,
)


class AnnualReportPDF:
    """Générateur de rapport annuel PDF pour RH"""

    def __init__(self, year=None):
        self.year = year or timezone.localdate().year
        self.buffer = BytesIO()
        self.pagesize = A4
        self.width, self.height = self.pagesize

    def generate_report(self, report_type='complete'):
        """
        Générer le rapport PDF
        report_type: 'complete' (tous les employés) ou 'summary' (résumé)
        """
        doc = SimpleDocTemplate(
            self.buffer,
            pagesize=self.pagesize,
            rightMargin=2 * cm,
            leftMargin=2 * cm,
            topMargin=2 * cm,
            bottomMargin=2 * cm,
        )

        # Construire le contenu
        story = []
        styles = getSampleStyleSheet()

        # Style personnalisé
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            textColor=colors.HexColor('#0066cc'),
            spaceAfter=30,
            alignment=TA_CENTER,
        )

        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=16,
            textColor=colors.HexColor('#333333'),
            spaceAfter=12,
            spaceBefore=12,
        )

        # Titre principal
        title = Paragraph(
            f"Rapport Annuel des Congés - {self.year}", title_style
        )
        story.append(title)

        subtitle = Paragraph(
            f"Généré le {timezone.localtime().strftime('%d/%m/%Y à %H:%M')}",
            styles['Normal'],
        )
        story.append(subtitle)
        story.append(Spacer(1, 0.5 * cm))

        # Section 1: Statistiques globales
        story.append(Paragraph("Statistiques Globales", heading_style))
        story.append(self._create_global_stats_table())
        story.append(Spacer(1, 0.5 * cm))

        # Section 2: Détails par employé
        story.append(Paragraph("Détails par Employé", heading_style))
        story.append(self._create_employee_details_table())
        story.append(Spacer(1, 0.5 * cm))

        # Section 3: Jours fériés de l'année
        story.append(PageBreak())
        story.append(Paragraph("Jours Fériés de l'Année", heading_style))
        story.append(self._create_holidays_table())
        story.append(Spacer(1, 0.5 * cm))

        # Section 4: Statistiques par mois
        story.append(Paragraph("Demandes par Mois", heading_style))
        story.append(self._create_monthly_stats_table())

        # Pied de page avec signature
        story.append(Spacer(1, 1 * cm))
        story.append(self._create_signature_section())

        # Section 5: Une page par employé ayant au moins un congé approuvé
        employee_pages = self._create_employee_leave_pages(
            heading_style, styles
        )
        story.extend(employee_pages)

        # Générer le PDF
        doc.build(
            story,
            onFirstPage=self._add_page_number,
            onLaterPages=self._add_page_number,
        )

        # Retourner le buffer
        self.buffer.seek(0)
        return self.buffer

    def _create_global_stats_table(self):
        """Créer le tableau des statistiques globales"""
        total_employees = people.employees().count()

        # Requests touching this year at all, not only those starting in
        # it: a leave running from December into January belongs to both.
        # A superuser is an administrator, not a member of staff, so
        # their own leave is not part of the staff figures either.
        requests = requests_overlapping_year(
            LeaveRequest.objects.filter(user__is_superuser=False), self.year
        )

        total_requests = requests.count()
        approved = requests.filter(status=LeaveStatus.APPROVED).count()
        rejected = requests.filter(
            status__in=[
                LeaveStatus.REJECTED_BY_HR,
                LeaveStatus.REJECTED_BY_CEO,
            ]
        ).count()
        pending = requests.filter(
            status__in=[LeaveStatus.PENDING, LeaveStatus.HR_APPROVED]
        ).count()
        cancelled = requests.filter(status=LeaveStatus.CANCELLED).count()

        # Only the days that fall inside this year are charged to it.
        total_days_taken = total_working_days_in_year(
            requests.filter(status=LeaveStatus.APPROVED), self.year
        )

        total_entitlement = (
            people.employees().aggregate(total=Sum('leave_entitlement'))[
                'total'
            ]
            or 0
        )

        total_adjustments = (
            LeaveAdjustment.objects.filter(
                user__role=Role.EMPLOYEE,
                user__is_superuser=False,
                year=self.year,
            ).aggregate(total=Sum('days'))['total']
            or 0
        )

        total_available = total_entitlement + total_adjustments
        total_remaining = total_available - total_days_taken
        usage_rate = (
            (total_days_taken / total_available * 100)
            if total_available > 0
            else 0
        )

        data = [
            ['Indicateur', 'Valeur'],
            ['Nombre d\'employés', str(total_employees)],
            ['Total demandes', str(total_requests)],
            ['Demandes approuvées', str(approved)],
            ['Demandes rejetées', str(rejected)],
            ['Demandes en attente', str(pending)],
            ['Demandes annulées', str(cancelled)],
            ['Total jours de droit', f"{total_entitlement} jours"],
            ['Total ajustements RH', f"{total_adjustments:+d} jours"],
            ['Total jours utilisés', f"{total_days_taken} jours"],
            ['Total jours restants', f"{total_remaining} jours"],
            ['Taux d\'utilisation', f"{usage_rate:.1f}%"],
        ]

        table = Table(data, colWidths=[10 * cm, 5 * cm])
        table.setStyle(
            TableStyle(
                [
                    (
                        'BACKGROUND',
                        (0, 0),
                        (-1, 0),
                        colors.HexColor('#0066cc'),
                    ),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 12),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                    ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    (
                        'ROWBACKGROUNDS',
                        (0, 1),
                        (-1, -1),
                        [colors.lightgrey, colors.white],
                    ),
                ]
            )
        )

        return table

    def _create_employee_details_table(self):
        """Créer le tableau détaillé par employé"""
        employees = list(people.employees_by_name())

        # One grouped query for the whole table. Asking each employee for
        # used_days_in_year and their adjustments separately cost three
        # queries a head, which is most of why a 30-employee report
        # issued 145 of them.
        balances = balances_for(employees, self.year)

        data = [['Employé', 'Droit', 'Ajust.', 'Utilisés', 'Restants', 'Taux']]

        for emp in employees:
            figures = balances[emp.pk]
            used = figures['used']
            adjustment = figures['adjustment']

            available = emp.leave_entitlement + adjustment
            remaining = figures['remaining']
            rate = (used / available * 100) if available > 0 else 0

            if rate < 50:
                status = 'Faible'
            elif rate < 80:
                status = 'Moyen'
            else:
                status = 'Eleve'

            data.append(
                [
                    f"{emp.get_full_name()}",
                    f"{emp.leave_entitlement}j",
                    f"{adjustment:+d}j" if adjustment else "-",
                    f"{used}j",
                    f"{remaining}j",
                    f"{rate:.0f}% ({status})",
                ]
            )

        table = Table(
            data,
            colWidths=[6 * cm, 2 * cm, 1.8 * cm, 2 * cm, 2 * cm, 2.7 * cm],
        )
        table.setStyle(
            TableStyle(
                [
                    (
                        'BACKGROUND',
                        (0, 0),
                        (-1, 0),
                        colors.HexColor('#0066cc'),
                    ),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('ALIGN', (0, 1), (0, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 11),
                    ('FONTSIZE', (0, 1), (-1, -1), 9),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    (
                        'ROWBACKGROUNDS',
                        (0, 1),
                        (-1, -1),
                        [colors.lightgrey, colors.white],
                    ),
                ]
            )
        )

        return table

    def _create_holidays_table(self):
        """Créer le tableau des jours fériés"""
        holidays = Holiday.objects.filter(date__year=self.year).order_by(
            'date'
        )

        data = [['Date', 'Description', 'Type']]

        for holiday in holidays:
            holiday_type = 'Fixe' if holiday.is_recurring else 'Ponctuel'
            data.append(
                [
                    holiday.date.strftime('%d/%m/%Y'),
                    holiday.description,
                    holiday_type,
                ]
            )

        if len(data) == 1:
            data.append(['Aucun jour férié configuré', '', ''])

        table = Table(data, colWidths=[4 * cm, 9 * cm, 3 * cm])
        table.setStyle(
            TableStyle(
                [
                    (
                        'BACKGROUND',
                        (0, 0),
                        (-1, 0),
                        colors.HexColor('#0066cc'),
                    ),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 11),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    (
                        'ROWBACKGROUNDS',
                        (0, 1),
                        (-1, -1),
                        [colors.lightgrey, colors.white],
                    ),
                ]
            )
        )

        return table

    def _create_monthly_stats_table(self):
        """Créer les statistiques mensuelles"""
        months = [
            'Janvier',
            'Février',
            'Mars',
            'Avril',
            'Mai',
            'Juin',
            'Juillet',
            'Août',
            'Septembre',
            'Octobre',
            'Novembre',
            'Décembre',
        ]

        data = [['Mois', 'Demandes', 'Approuvées', 'Jours Pris']]

        # One grouped query for the twelve rows. The loop used to issue
        # three queries a month, 36 in all, for a table that never
        # depends on anything but this one aggregate.
        totals = {month: [0, 0, 0] for month in range(1, 13)}
        for row in (
            LeaveRequest.objects.filter(submitted_at__year=self.year)
            .annotate(month=ExtractMonth('submitted_at'))
            .values('month', 'status')
            .annotate(count=Count('id'), days=Sum('number_of_days'))
        ):
            bucket = totals[row['month']]
            bucket[0] += row['count']
            if row['status'] == LeaveStatus.APPROVED:
                bucket[1] += row['count']
                bucket[2] += row['days'] or 0

        for month_num in range(1, 13):
            total, approved, days = totals[month_num]
            data.append(
                [months[month_num - 1], str(total), str(approved), f"{days}j"]
            )

        table = Table(data, colWidths=[4 * cm, 3 * cm, 3 * cm, 3 * cm])
        table.setStyle(
            TableStyle(
                [
                    (
                        'BACKGROUND',
                        (0, 0),
                        (-1, 0),
                        colors.HexColor('#0066cc'),
                    ),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('ALIGN', (0, 1), (0, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 11),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    (
                        'ROWBACKGROUNDS',
                        (0, 1),
                        (-1, -1),
                        [colors.lightgrey, colors.white],
                    ),
                ]
            )
        )

        return table

    def _create_employee_leave_pages(self, heading_style, styles):
        """
        Créer une page par employé ayant au moins un congé approuvé cette année.
        Retourne une liste d'éléments à ajouter au story.
        """
        story_elements = []

        # Style pour le nom de l'employé en titre de page
        emp_title_style = ParagraphStyle(
            'EmployeeTitle',
            parent=styles['Heading2'],
            fontSize=16,
            textColor=colors.HexColor('#0066cc'),
            spaceAfter=6,
            spaceBefore=0,
        )

        # Style pour le sous-titre (année)
        emp_subtitle_style = ParagraphStyle(
            'EmployeeSubtitle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#666666'),
            spaceAfter=14,
        )

        # Style pour la ligne de total
        total_style = ParagraphStyle(
            'TotalLine',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#333333'),
            alignment=TA_RIGHT,
            spaceBefore=6,
        )

        # Récupérer uniquement les employés ayant au moins un congé approuvé cette année
        employees_with_leaves = (
            people.employees()
            .filter(
                leave_requests__status=LeaveStatus.APPROVED,
                leave_requests__start_date__lte=date(self.year, 12, 31),
                leave_requests__end_date__gte=date(self.year, 1, 1),
            )
            .distinct()
            .order_by('last_name', 'first_name')
        )
        employees_with_leaves = list(employees_with_leaves)

        # Every approved leave of those employees, in one query, grouped
        # by employee here rather than queried per page.
        leaves_by_employee = defaultdict(list)
        for leave in requests_overlapping_year(
            LeaveRequest.objects.filter(
                user__in=employees_with_leaves,
                status=LeaveStatus.APPROVED,
            ),
            self.year,
        ).order_by('start_date'):
            leaves_by_employee[leave.user_id].append(leave)

        # The holiday table matters only for a leave spanning two years,
        # and then only once for the whole report.
        holidays = None
        if any(
            leave.spans_two_years()
            for leaves in leaves_by_employee.values()
            for leave in leaves
        ):
            holidays = holidays_in_range(
                date(self.year, 1, 1), date(self.year, 12, 31)
            )

        for emp in employees_with_leaves:
            # Saut de page avant chaque employé
            story_elements.append(PageBreak())

            # Titre : nom de l'employé
            story_elements.append(
                Paragraph(emp.get_full_name(), emp_title_style)
            )
            story_elements.append(
                Paragraph(
                    f"Historique des congés approuvés — {self.year}",
                    emp_subtitle_style,
                )
            )

            approved_leaves = leaves_by_employee[emp.pk]

            # Construire le tableau
            data = [['Date début', 'Date fin', 'Nombre de jours']]
            total_days = 0

            for leave in approved_leaves:
                # Days charged to this year, which is less than
                # number_of_days for a leave straddling 31 December.
                days = working_days_in_year(
                    leave, self.year, holidays=holidays
                )
                total_days += days
                label = f"{days} j"
                if leave.spans_two_years():
                    label += f" (sur {leave.number_of_days} j)"
                data.append(
                    [
                        leave.start_date.strftime('%d/%m/%Y'),
                        leave.end_date.strftime('%d/%m/%Y'),
                        label,
                    ]
                )

            table = Table(data, colWidths=[5 * cm, 5 * cm, 5 * cm])
            table.setStyle(
                TableStyle(
                    [
                        (
                            'BACKGROUND',
                            (0, 0),
                            (-1, 0),
                            colors.HexColor('#0066cc'),
                        ),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 11),
                        ('FONTSIZE', (0, 1), (-1, -1), 10),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 10),
                        ('TOPPADDING', (0, 0), (-1, 0), 10),
                        (
                            'GRID',
                            (0, 0),
                            (-1, -1),
                            0.5,
                            colors.HexColor('#cccccc'),
                        ),
                        (
                            'ROWBACKGROUNDS',
                            (0, 1),
                            (-1, -1),
                            [colors.white, colors.HexColor('#f5f5f5')],
                        ),
                    ]
                )
            )

            story_elements.append(table)

            # Ligne de total
            story_elements.append(
                Paragraph(f"Total : {total_days} jours pris", total_style)
            )

        return story_elements

    def _create_signature_section(self):
        """Créer la section signature"""
        styles = getSampleStyleSheet()

        signature_style = ParagraphStyle(
            'Signature',
            parent=styles['Normal'],
            fontSize=10,
            alignment=TA_RIGHT,
        )

        signature_text = f"""
        <br/><br/>
        ___________________________<br/>
        Signature RH<br/>
        Date: {timezone.localtime().strftime('%d/%m/%Y')}
        """

        return Paragraph(signature_text, signature_style)

    def _add_page_number(self, canvas, doc):
        """Ajouter numéro de page"""
        page_num = canvas.getPageNumber()
        text = f"Page {page_num}"
        canvas.saveState()
        canvas.setFont('Helvetica', 9)
        canvas.drawRightString(self.width - 2 * cm, 1 * cm, text)
        canvas.restoreState()
