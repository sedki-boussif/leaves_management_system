# leave_management/models.py

from django.db import models
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from datetime import date, timedelta

class User(AbstractUser):
    """Extended user model with employee-specific fields"""
    ROLE_CHOICES = [
        ('EMPLOYEE', 'Employé'),
        ('HR', 'RH'),
        ('CEO', 'Directeur Général'),
    ]
    
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='EMPLOYEE')
    leave_entitlement = models.IntegerField(
        default=30,
        validators=[MinValueValidator(0)],
        help_text="Droit aux congés annuels en jours"
    )
    
    class Meta:
        db_table = 'users'
    
    def __str__(self):
        return f"{self.get_full_name()} ({self.username})"
    
    @property
    def used_days(self):
        """Calculate total approved leave days for current year"""
        current_year = date.today().year
        approved_requests = self.leave_requests.filter(
            status='APPROVED',
            start_date__year=current_year
        )
        return sum(req.number_of_days for req in approved_requests)
    
    @property
    def balance_adjustment(self):
        """Sum of HR balance adjustments for the current year (can be negative)"""
        current_year = date.today().year
        return sum(
            adj.days for adj in self.leave_adjustments.filter(year=current_year)
        )

    @property
    def remaining_days(self):
        """Calculate remaining leave days, including HR balance adjustments"""
        return self.leave_entitlement + self.balance_adjustment - self.used_days


class Holiday(models.Model):
    """Public holidays that are excluded from leave calculations"""
    date = models.DateField(unique=True)
    description = models.CharField(max_length=200)
    is_recurring = models.BooleanField(default=False)  # NEW FIELD
    month = models.IntegerField(null=True, blank=True)  # NEW FIELD
    day = models.IntegerField(null=True, blank=True)    # NEW FIELD
    
    class Meta:
        db_table = 'holidays'
        ordering = ['date']
    
    def __str__(self):
        return f"{self.description} ({self.date})"


class LeaveRequest(models.Model):
    """Employee leave request with two-stage approval (HR → CEO)"""
    STATUS_CHOICES = [
        ('PENDING', 'En attente RH'),
        ('HR_APPROVED', 'Approuvé RH - En attente CEO'),
        ('REJECTED_BY_HR', 'Rejeté par RH'),
        ('APPROVED', 'Approuvé par CEO'),
        ('REJECTED_BY_CEO', 'Rejeté par CEO'),
        ('CANCELLED', 'Annulé'),
    ]
    
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='leave_requests'
    )
    start_date = models.DateField()
    end_date = models.DateField()
    number_of_days = models.IntegerField(validators=[MinValueValidator(1)])
    reason = models.TextField(blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='PENDING'
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    
    # HR Review (Stage 1)
    hr_reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='hr_reviews',
        verbose_name="Examiné par (RH)"
    )
    hr_reviewed_at = models.DateTimeField(null=True, blank=True)
    hr_notes = models.TextField(blank=True, null=True)
    
    # CEO Decision (Stage 2)
    ceo_decision_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ceo_decisions',
        verbose_name="Décision par (CEO)"
    )
    ceo_decision_at = models.DateTimeField(null=True, blank=True)
    ceo_notes = models.TextField(blank=True, null=True)
    
    # Legacy fields (for backward compatibility)
    decision_at = models.DateTimeField(null=True, blank=True)
    decision_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='decisions_made'
    )
    
    class Meta:
        db_table = 'leave_requests'
        ordering = ['-submitted_at']
    
    def __str__(self):
        return f"{self.user.username}: {self.start_date} to {self.end_date} ({self.status})"
    
    def get_approval_stage(self):
        """Get current approval stage as human-readable text"""
        stages = {
            'PENDING': 'Étape 1/2: En attente d\'examen RH',
            'HR_APPROVED': 'Étape 2/2: Approuvé RH, en attente décision CEO',
            'REJECTED_BY_HR': 'Rejeté par RH (pas envoyé au CEO)',
            'APPROVED': 'Approuvé - Décision finale du CEO',
            'REJECTED_BY_CEO': 'Rejeté par le CEO',
            'CANCELLED': 'Annulé par l\'employé',
        }
        return stages.get(self.status, self.status)
    
    def can_be_cancelled(self):
        """Check if request can be cancelled by employee"""
        return self.status in ['PENDING', 'HR_APPROVED']
    
    def clean(self):
        """Validate the leave request"""
        from django.core.exceptions import ValidationError
        
        if self.start_date and self.end_date:
            if self.end_date < self.start_date:
                raise ValidationError("End date must be after start date")
            
            # Calculate business days
            calculated_days = calculate_leave_days(self.start_date, self.end_date)
            if calculated_days <= 0:
                raise ValidationError("Leave request must include at least one working day")


class AuditLog(models.Model):
    """Audit trail for leave request decisions"""
    ACTION_CHOICES = [
        ('SUBMITTED', 'Soumis'),
        ('HR_APPROVED', 'Approuvé par RH'),
        ('HR_REJECTED', 'Rejeté par RH'),
        ('CEO_APPROVED', 'Approuvé par CEO'),
        ('CEO_REJECTED', 'Rejeté par CEO'),
        ('CANCELLED', 'Annulé'),
    ]
    
    leave_request = models.ForeignKey(
        LeaveRequest,
        on_delete=models.CASCADE,
        related_name='audit_logs'
    )
    action = models.CharField(max_length=50, choices=ACTION_CHOICES)
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    performed_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True, null=True)
    
    class Meta:
        db_table = 'audit_logs'
        ordering = ['-performed_at']
    
    def __str__(self):
        return f"{self.action} by {self.performed_by} at {self.performed_at}"


class LeaveAdjustment(models.Model):
    """
    Manual correction applied by HR to an employee's leave balance for a
    given year. Positive days add to the balance, negative days remove from
    it. The annual entitlement and the approved requests are left untouched,
    so the origin of every balance change stays traceable.
    """
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='leave_adjustments',
        verbose_name="Employé"
    )
    year = models.IntegerField(verbose_name="Année")
    days = models.IntegerField(
        verbose_name="Jours ajustés",
        help_text="Positif pour ajouter des jours, négatif pour en retirer"
    )
    reason = models.TextField(verbose_name="Motif")
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='adjustments_made',
        verbose_name="Effectué par"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'leave_adjustments'
        ordering = ['-created_at']
        verbose_name = "Ajustement de solde"
        verbose_name_plural = "Ajustements de solde"

    def __str__(self):
        sign = '+' if self.days >= 0 else ''
        return f"{self.user.username} {self.year}: {sign}{self.days} jours"


def calculate_leave_days(start_date, end_date):
    """
    Calculate number of working days between start and end date (inclusive),
    excluding weekends and public holidays.
    """
    if end_date < start_date:
        return 0
    
    # Get all holidays in the date range
    holidays = set(
        Holiday.objects.filter(
            date__gte=start_date,
            date__lte=end_date
        ).values_list('date', flat=True)
    )
    
    working_days = 0
    current_date = start_date
    
    while current_date <= end_date:
        # Check if it's a weekday (Monday=0, Sunday=6)
        if current_date.weekday() != 6:  # Monday to saturday
            # Check if it's not a holiday
            if current_date not in holidays:
                working_days += 1
        current_date += timedelta(days=1)
    
    return working_days