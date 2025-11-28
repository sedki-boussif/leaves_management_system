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
    def remaining_days(self):
        """Calculate remaining leave days"""
        return self.leave_entitlement - self.used_days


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
    """Employee leave request"""
    STATUS_CHOICES = [
        ('PENDING', 'En attente'),
        ('APPROVED', 'Approuvé'),
        ('REJECTED', 'Rejeté'),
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
    leave_request = models.ForeignKey(
        LeaveRequest,
        on_delete=models.CASCADE,
        related_name='audit_logs'
    )
    action = models.CharField(max_length=50)
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    performed_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True, null=True)
    
    class Meta:
        db_table = 'audit_logs'
        ordering = ['-performed_at']
    
    def __str__(self):
        return f"{self.action} by {self.performed_by} at {self.performed_at}"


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