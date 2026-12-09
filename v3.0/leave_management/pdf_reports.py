# leave_management/pdf_reports.py

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, cm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, Image
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
from reportlab.pdfgen import canvas
from datetime import date

from django.utils import timezone
from django.db.models import Sum, Count, Q
from io import BytesIO
import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')  # Backend sans interface graphique

from .models import (
    User, LeaveRequest, Holiday, LeaveAdjustment,
    LeaveStatus, Role,
    requests_overlapping_year, total_working_days_in_year,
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
            rightMargin=2*cm,
            leftMargin=2*cm,
            topMargin=2*cm,
            bottomMargin=2*cm,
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
        title = Paragraph(f"Rapport Annuel des Congés - {self.year}", title_style)
        story.append(title)
        
        subtitle = Paragraph(
            f"Généré le {timezone.localtime().strftime('%d/%m/%Y à %H:%M')}",
            styles['Normal']
        )
        story.append(subtitle)
        story.append(Spacer(1, 0.5*cm))
        
        # Section 1: Statistiques globales
        story.append(Paragraph("Statistiques Globales", heading_style))
        story.append(self._create_global_stats_table())
        story.append(Spacer(1, 0.5*cm))
        
        # Section 2: Détails par employé
        story.append(Paragraph("Détails par Employé", heading_style))
        story.append(self._create_employee_details_table())
        story.append(Spacer(1, 0.5*cm))
        
        # Section 3: Jours fériés de l'année
        story.append(PageBreak())
        story.append(Paragraph("Jours Fériés de l'Année", heading_style))
        story.append(self._create_holidays_table())
        story.append(Spacer(1, 0.5*cm))
        
        # Section 4: Statistiques par mois
        story.append(Paragraph("Demandes par Mois", heading_style))
        story.append(self._create_monthly_stats_table())
        
        # Pied de page avec signature
        story.append(Spacer(1, 1*cm))
        story.append(self._create_signature_section())
        
        # Section 5: Une page par employé ayant au moins un congé approuvé
        employee_pages = self._create_employee_leave_pages(heading_style, styles)
        story.extend(employee_pages)
        
        # Générer le PDF
        doc.build(story, onFirstPage=self._add_page_number, onLaterPages=self._add_page_number)
        
        # Retourner le buffer
        self.buffer.seek(0)
        return self.buffer
    
    def _create_global_stats_table(self):
        """Créer le tableau des statistiques globales"""
        total_employees = User.objects.filter(role=Role.EMPLOYEE).count()
        
        # Requests touching this year at all, not only those starting in
        # it: a leave running from December into January belongs to both.
        requests = requests_overlapping_year(
            LeaveRequest.objects.all(), self.year
        )
        
        total_requests = requests.count()
        approved = requests.filter(status=LeaveStatus.APPROVED).count()
        rejected = requests.filter(
            status__in=[LeaveStatus.REJECTED_BY_HR, LeaveStatus.REJECTED_BY_CEO]
        ).count()
        pending = requests.filter(
            status__in=[LeaveStatus.PENDING, LeaveStatus.HR_APPROVED]
        ).count()
        cancelled = requests.filter(status=LeaveStatus.CANCELLED).count()
        
        # Only the days that fall inside this year are charged to it.
        total_days_taken = total_working_days_in_year(
            requests.filter(status=LeaveStatus.APPROVED), self.year
        )
        
        total_entitlement = User.objects.filter(role=Role.EMPLOYEE).aggregate(
            total=Sum('leave_entitlement')
        )['total'] or 0
        
        total_adjustments = LeaveAdjustment.objects.filter(
            user__role=Role.EMPLOYEE,
            year=self.year
        ).aggregate(total=Sum('days'))['total'] or 0
        
        total_available = total_entitlement + total_adjustments
        total_remaining = total_available - total_days_taken
        usage_rate = (total_days_taken / total_available * 100) if total_available > 0 else 0
        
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
        
        table = Table(data, colWidths=[10*cm, 5*cm])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0066cc')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.lightgrey, colors.white]),
        ]))
        
        return table
    
    def _create_employee_details_table(self):
        """Créer le tableau détaillé par employé"""
        employees = User.objects.filter(role=Role.EMPLOYEE).order_by('last_name', 'first_name')
        
        data = [
            ['Employé', 'Droit', 'Ajust.', 'Utilisés', 'Restants', 'Taux']
        ]
        
        for emp in employees:
            used = emp.used_days_in_year(self.year)
            
            adjustment = LeaveAdjustment.objects.filter(
                user=emp,
                year=self.year
            ).aggregate(total=Sum('days'))['total'] or 0
            
            available = emp.leave_entitlement + adjustment
            remaining = available - used
            rate = (used / available * 100) if available > 0 else 0
            
            if rate < 50:
                status = 'Faible'
            elif rate < 80:
                status = 'Moyen'
            else:
                status = 'Eleve'
            
            data.append([
                f"{emp.get_full_name()}",
                f"{emp.leave_entitlement}j",
                f"{adjustment:+d}j" if adjustment else "-",
                f"{used}j",
                f"{remaining}j",
                f"{rate:.0f}% ({status})"
            ])
        
        table = Table(data, colWidths=[6*cm, 2*cm, 1.8*cm, 2*cm, 2*cm, 2.7*cm])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0066cc')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('ALIGN', (0, 1), (0, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 11),
            ('FONTSIZE', (0, 1), (-1, -1), 9),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.lightgrey, colors.white]),
        ]))
        
        return table
    
    def _create_holidays_table(self):
        """Créer le tableau des jours fériés"""
        holidays = Holiday.objects.filter(
            date__year=self.year
        ).order_by('date')
        
        data = [['Date', 'Description', 'Type']]
        
        for holiday in holidays:
            holiday_type = 'Fixe' if holiday.is_recurring else 'Ponctuel'
            data.append([
                holiday.date.strftime('%d/%m/%Y'),
                holiday.description,
                holiday_type
            ])
        
        if len(data) == 1:
            data.append(['Aucun jour férié configuré', '', ''])
        
        table = Table(data, colWidths=[4*cm, 9*cm, 3*cm])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0066cc')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 11),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.lightgrey, colors.white]),
        ]))
        
        return table
    
    def _create_monthly_stats_table(self):
        """Créer les statistiques mensuelles"""
        months = [
            'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
            'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'
        ]
        
        data = [['Mois', 'Demandes', 'Approuvées', 'Jours Pris']]
        
        for month_num in range(1, 13):
            requests = LeaveRequest.objects.filter(
                submitted_at__year=self.year,
                submitted_at__month=month_num
            )
            
            total = requests.count()
            approved = requests.filter(status=LeaveStatus.APPROVED).count()
            days = requests.filter(status=LeaveStatus.APPROVED).aggregate(
                total=Sum('number_of_days')
            )['total'] or 0
            
            data.append([
                months[month_num - 1],
                str(total),
                str(approved),
                f"{days}j"
            ])
        
        table = Table(data, colWidths=[4*cm, 3*cm, 3*cm, 3*cm])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0066cc')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('ALIGN', (0, 1), (0, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 11),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.lightgrey, colors.white]),
        ]))
        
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
        employees_with_leaves = User.objects.filter(
            role=Role.EMPLOYEE,
            leave_requests__status=LeaveStatus.APPROVED,
            leave_requests__start_date__lte=date(self.year, 12, 31),
            leave_requests__end_date__gte=date(self.year, 1, 1),
        ).distinct().order_by('last_name', 'first_name')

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
                    emp_subtitle_style
                )
            )

            # Récupérer les congés approuvés triés par date de début
            approved_leaves = requests_overlapping_year(
                LeaveRequest.objects.filter(user=emp, status=LeaveStatus.APPROVED),
                self.year,
            ).order_by('start_date')

            # Construire le tableau
            data = [['Date début', 'Date fin', 'Nombre de jours']]
            total_days = 0

            for leave in approved_leaves:
                # Days charged to this year, which is less than
                # number_of_days for a leave straddling 31 December.
                days = working_days_in_year(leave, self.year)
                total_days += days
                label = f"{days} j"
                if leave.spans_two_years():
                    label += f" (sur {leave.number_of_days} j)"
                data.append([
                    leave.start_date.strftime('%d/%m/%Y'),
                    leave.end_date.strftime('%d/%m/%Y'),
                    label,
                ])

            table = Table(data, colWidths=[5*cm, 5*cm, 5*cm])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0066cc')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 11),
                ('FONTSIZE', (0, 1), (-1, -1), 10),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 10),
                ('TOPPADDING', (0, 0), (-1, 0), 10),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f5f5f5')]),
            ]))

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
        canvas.drawRightString(self.width - 2*cm, 1*cm, text)
        canvas.restoreState()
