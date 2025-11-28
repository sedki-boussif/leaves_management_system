# leave_management/pdf_reports.py

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, cm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, Image
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
from reportlab.pdfgen import canvas
from datetime import datetime, date
from django.db.models import Sum, Count, Q
from io import BytesIO
import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')  # Backend sans interface graphique

from .models import User, LeaveRequest, Holiday


class AnnualReportPDF:
    """Générateur de rapport annuel PDF pour RH"""
    
    def __init__(self, year=None):
        self.year = year or datetime.now().year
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
            f"Généré le {datetime.now().strftime('%d/%m/%Y à %H:%M')}",
            styles['Normal']
        )
        story.append(subtitle)
        story.append(Spacer(1, 0.5*cm))
        
        # Section 1: Statistiques globales
        story.append(Paragraph("📊 Statistiques Globales", heading_style))
        story.append(self._create_global_stats_table())
        story.append(Spacer(1, 0.5*cm))
        
        
        
        # Section 3: Détails par employé
        story.append(Paragraph("👥 Détails par Employé", heading_style))
        story.append(self._create_employee_details_table())
        story.append(Spacer(1, 0.5*cm))
        
        # Section 4: Jours fériés de l'année
        story.append(PageBreak())
        story.append(Paragraph("🗓️ Jours Fériés de l'Année", heading_style))
        story.append(self._create_holidays_table())
        story.append(Spacer(1, 0.5*cm))
        
        # Section 5: Statistiques par mois
        story.append(Paragraph("📅 Demandes par Mois", heading_style))
        story.append(self._create_monthly_stats_table())
        
        # Pied de page avec signature
        story.append(Spacer(1, 1*cm))
        story.append(self._create_signature_section())
        
        # Générer le PDF
        doc.build(story, onFirstPage=self._add_page_number, onLaterPages=self._add_page_number)
        
        # Retourner le buffer
        self.buffer.seek(0)
        return self.buffer
    
    def _create_global_stats_table(self):
        """Créer le tableau des statistiques globales"""
        # Calculer les statistiques
        total_employees = User.objects.filter(role='EMPLOYEE').count()
        
        # Demandes de l'année
        requests = LeaveRequest.objects.filter(
            start_date__year=self.year
        )
        
        total_requests = requests.count()
        approved = requests.filter(status='APPROVED').count()
        rejected = requests.filter(status='REJECTED').count()
        pending = requests.filter(status='PENDING').count()
        cancelled = requests.filter(status='CANCELLED').count()
        
        # Total jours approuvés
        total_days_taken = requests.filter(status='APPROVED').aggregate(
            total=Sum('number_of_days')
        )['total'] or 0
        
        # Jours disponibles totaux
        total_entitlement = User.objects.filter(role='EMPLOYEE').aggregate(
            total=Sum('leave_entitlement')
        )['total'] or 0
        
        # Jours restants
        total_remaining = total_entitlement - total_days_taken
        
        # Taux d'utilisation
        usage_rate = (total_days_taken / total_entitlement * 100) if total_entitlement > 0 else 0
        
        data = [
            ['Indicateur', 'Valeur'],
            ['Nombre d\'employés', str(total_employees)],
            ['Total demandes', str(total_requests)],
            ['Demandes approuvées', str(approved)],
            ['Demandes rejetées', str(rejected)],
            ['Demandes en attente', str(pending)],
            ['Demandes annulées', str(cancelled)],
            ['Total jours de droit', f"{total_entitlement} jours"],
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
        employees = User.objects.filter(role='EMPLOYEE').order_by('last_name', 'first_name')
        
        data = [
            ['Employé', 'Droit', 'Utilisés', 'Restants', 'Taux']
        ]
        
        for emp in employees:
            # Calculer les jours utilisés pour cette année
            used = LeaveRequest.objects.filter(
                user=emp,
                status='APPROVED',
                start_date__year=self.year
            ).aggregate(total=Sum('number_of_days'))['total'] or 0
            
            remaining = emp.leave_entitlement - used
            rate = (used / emp.leave_entitlement * 100) if emp.leave_entitlement > 0 else 0
            
            # Couleur selon le taux d'utilisation
            if rate < 50:
                status = '🟢'
            elif rate < 80:
                status = '🟡'
            else:
                status = '🔴'
            
            data.append([
                f"{emp.get_full_name()}",
                f"{emp.leave_entitlement}j",
                f"{used}j",
                f"{remaining}j",
                f"{status} {rate:.0f}%"
            ])
        
        table = Table(data, colWidths=[7*cm, 2*cm, 2*cm, 2*cm, 2*cm])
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
            approved = requests.filter(status='APPROVED').count()
            days = requests.filter(status='APPROVED').aggregate(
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
    
    def _create_leave_distribution_chart(self):
        """Créer un graphique de distribution des congés"""
        try:
            # Données pour le graphique
            employees = User.objects.filter(role='EMPLOYEE')[:10]  # Top 10
            names = []
            used_days = []
            remaining_days = []
            
            for emp in employees:
                used = LeaveRequest.objects.filter(
                    user=emp,
                    status='APPROVED',
                    start_date__year=self.year
                ).aggregate(total=Sum('number_of_days'))['total'] or 0
                
                remaining = emp.leave_entitlement - used
                
                names.append(emp.last_name[:10])
                used_days.append(used)
                remaining_days.append(remaining)
            
            if not names:
                return None
            
            # Créer le graphique
            fig, ax = plt.subplots(figsize=(10, 4))
            
            x = range(len(names))
            width = 0.35
            
            ax.bar([i - width/2 for i in x], used_days, width, label='Utilisés', color='#ff6b6b')
            ax.bar([i + width/2 for i in x], remaining_days, width, label='Restants', color='#4ecdc4')
            
            ax.set_xlabel('Employés')
            ax.set_ylabel('Jours')
            ax.set_title(f'Distribution des Congés - {self.year}')
            ax.set_xticks(x)
            ax.set_xticklabels(names, rotation=45, ha='right')
            ax.legend()
            ax.grid(axis='y', alpha=0.3)
            
            plt.tight_layout()
            
            # Sauvegarder dans un buffer
            img_buffer = BytesIO()
            plt.savefig(img_buffer, format='png', dpi=150, bbox_inches='tight')
            img_buffer.seek(0)
            plt.close()
            
            # Créer l'image pour ReportLab
            img = Image(img_buffer, width=15*cm, height=6*cm)
            return img
            
        except Exception as e:
            print(f"Erreur création graphique: {e}")
            return None
    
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
        Date: {datetime.now().strftime('%d/%m/%Y')}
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


def generate_employee_report(employee, year=None):
    """Générer un rapport individuel pour un employé"""
    year = year or datetime.now().year
    buffer = BytesIO()
    
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    story = []
    styles = getSampleStyleSheet()
    
    # Titre
    title = Paragraph(
        f"Rapport de Congés - {employee.get_full_name()}<br/>{year}",
        styles['Title']
    )
    story.append(title)
    story.append(Spacer(1, 0.5*cm))
    
    # Informations employé
    info_data = [
        ['Information', 'Valeur'],
        ['Nom complet', employee.get_full_name()],
        ['Email', employee.email],
        ['Droit annuel', f"{employee.leave_entitlement} jours"],
    ]
    
    # Calculer statistiques
    used = LeaveRequest.objects.filter(
        user=employee,
        status='APPROVED',
        start_date__year=year
    ).aggregate(total=Sum('number_of_days'))['total'] or 0
    
    remaining = employee.leave_entitlement - used
    
    info_data.extend([
        ['Jours utilisés', f"{used} jours"],
        ['Jours restants', f"{remaining} jours"],
        ['Taux d\'utilisation', f"{(used/employee.leave_entitlement*100):.1f}%"],
    ])
    
    info_table = Table(info_data, colWidths=[7*cm, 8*cm])
    info_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
    ]))
    
    story.append(info_table)
    story.append(Spacer(1, 0.5*cm))
    
    # Historique des demandes
    story.append(Paragraph("Historique des Demandes", styles['Heading2']))
    
    requests = LeaveRequest.objects.filter(
        user=employee,
        start_date__year=year
    ).order_by('-submitted_at')
    
    if requests.exists():
        req_data = [['Date début', 'Date fin', 'Jours', 'Statut']]
        
        for req in requests:
            status_map = {
                'PENDING': '🟡 En attente',
                'APPROVED': '🟢 Approuvé',
                'REJECTED': '🔴 Rejeté',
                'CANCELLED': '⚫ Annulé',
            }
            
            req_data.append([
                req.start_date.strftime('%d/%m/%Y'),
                req.end_date.strftime('%d/%m/%Y'),
                str(req.number_of_days),
                status_map.get(req.status, req.status)
            ])
        
        req_table = Table(req_data, colWidths=[3.5*cm, 3.5*cm, 2*cm, 6*cm])
        req_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
        ]))
        
        story.append(req_table)
    else:
        story.append(Paragraph("Aucune demande pour cette année.", styles['Normal']))
    
    doc.build(story)
    buffer.seek(0)
    return buffer
