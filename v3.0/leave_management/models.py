# leave_management/models.py

from django.db import models
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.utils import timezone
from datetime import date, timedelta


class Role(models.TextChoices):
    """
    Application roles.

    The stored values are the historical strings and must not change —
    they are in the production `users` table. Only a superuser may grant
    HR or CEO; see forms.ActorRoleMixin.
    """

    EMPLOYEE = 'EMPLOYEE', 'Employé'
    HR = 'HR', 'RH'
    CEO = 'CEO', 'Directeur Général'


class LeaveStatus(models.TextChoices):
    """
    Where a request stands in the two-stage approval.

    The stored values and the French labels are both unchanged: the
    values are in the production `leave_requests` table and the labels
    are what `get_status_display()` renders in the templates.
    """

    PENDING = 'PENDING', 'En attente RH'
    HR_APPROVED = 'HR_APPROVED', 'Approuvé RH - En attente CEO'
    REJECTED_BY_HR = 'REJECTED_BY_HR', 'Rejeté par RH'
    APPROVED = 'APPROVED', 'Approuvé par CEO'
    REJECTED_BY_CEO = 'REJECTED_BY_CEO', 'Rejeté par CEO'
    CANCELLED = 'CANCELLED', 'Annulé'


class AuditAction(models.TextChoices):
    """What an audit log entry records. Stored values unchanged."""

    SUBMITTED = 'SUBMITTED', 'Soumis'
    HR_APPROVED = 'HR_APPROVED', 'Approuvé par RH'
    HR_REJECTED = 'HR_REJECTED', 'Rejeté par RH'
    CEO_APPROVED = 'CEO_APPROVED', 'Approuvé par CEO'
    CEO_REJECTED = 'CEO_REJECTED', 'Rejeté par CEO'
    CANCELLED = 'CANCELLED', 'Annulé'


#: Requests that are neither refused nor finished: the days are committed
#: even though no final decision has been taken.
PENDING_STATUSES = (LeaveStatus.PENDING, LeaveStatus.HR_APPROVED)

#: Statuses that occupy dates on the calendar, used for overlap checks.
ACTIVE_STATUSES = (
    LeaveStatus.PENDING,
    LeaveStatus.HR_APPROVED,
    LeaveStatus.APPROVED,
)

#: Roles that carry approval powers, so may only be granted by a superuser.
PRIVILEGED_ROLES = (Role.HR, Role.CEO)


class User(AbstractUser):
    """Extended user model with employee-specific fields"""

    #: Kept as an alias so existing imports and forms keep working.
    ROLE_CHOICES = Role.choices

    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.EMPLOYEE
    )
    leave_entitlement = models.IntegerField(
        default=30,
        validators=[MinValueValidator(0)],
        help_text="Droit aux congés annuels en jours"
    )
    
    class Meta:
        db_table = 'users'
    
    def __str__(self):
        return f"{self.get_full_name()} ({self.username})"
    
    def used_days_in_year(self, year):
        """
        Approved leave days charged to `year`.

        A leave from 28/12 to 05/01 belongs to two entitlements. Summing
        `number_of_days` on requests filtered by `start_date__year` put
        all nine days on the first year and none on the second, so the
        employee silently lost days in January.
        """
        return total_working_days_in_year(
            requests_overlapping_year(
                self.leave_requests.filter(status=LeaveStatus.APPROVED), year
            ),
            year,
        )

    def pending_days_in_year(self, year):
        """
        Days already committed to requests awaiting a decision.

        PENDING and HR_APPROVED requests are not approved yet, but the
        employee cannot spend those days twice: an approval that would
        push the balance negative has to be a deliberate decision, not a
        surprise.
        """
        return total_working_days_in_year(
            requests_overlapping_year(
                self.leave_requests.filter(
                    status__in=PENDING_STATUSES
                ),
                year,
            ),
            year,
        )

    @property
    def used_days(self):
        """Approved leave days for the current year."""
        return self.used_days_in_year(timezone.localdate().year)

    @property
    def pending_days(self):
        """Days awaiting an RH or CEO decision, for the current year."""
        return self.pending_days_in_year(timezone.localdate().year)

    def balance_adjustment_in_year(self, year):
        """Sum of HR balance adjustments for `year` (may be negative)."""
        return sum(
            adj.days for adj in self.leave_adjustments.filter(year=year)
        )

    def remaining_days_in_year(self, year):
        """Entitlement plus adjustments, less the approved leave of `year`."""
        return (
            self.leave_entitlement
            + self.balance_adjustment_in_year(year)
            - self.used_days_in_year(year)
        )

    def available_days_in_year(self, year):
        """
        What the employee may still ask for in `year`.

        The remaining balance alone over-states it: days already tied up
        in requests awaiting a decision would otherwise be requested a
        second time.
        """
        return (
            self.remaining_days_in_year(year)
            - self.pending_days_in_year(year)
        )

    @property
    def balance_adjustment(self):
        """Sum of HR balance adjustments for the current year (can be negative)"""
        return self.balance_adjustment_in_year(timezone.localdate().year)

    @property
    def remaining_days(self):
        """Remaining days once approved leave and HR adjustments are applied."""
        return self.remaining_days_in_year(timezone.localdate().year)

    @property
    def available_days(self):
        """
        What the employee may still ask for: the remaining balance minus
        the days already tied up in requests under review.
        """
        return self.available_days_in_year(timezone.localdate().year)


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

    #: Kept as an alias so existing imports keep working.
    STATUS_CHOICES = LeaveStatus.choices

    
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
        choices=LeaveStatus.choices,
        default=LeaveStatus.PENDING,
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
            LeaveStatus.PENDING: 'Étape 1/2: En attente d\'examen RH',
            LeaveStatus.HR_APPROVED: 'Étape 2/2: Approuvé RH, en attente décision CEO',
            LeaveStatus.REJECTED_BY_HR: 'Rejeté par RH (pas envoyé au CEO)',
            LeaveStatus.APPROVED: 'Approuvé - Décision finale du CEO',
            LeaveStatus.REJECTED_BY_CEO: 'Rejeté par le CEO',
            LeaveStatus.CANCELLED: 'Annulé par l\'employé',
        }
        return stages.get(self.status, self.status)
    
    def can_be_cancelled(self):
        """Check if request can be cancelled by employee"""
        return self.status in PENDING_STATUSES

    def working_days_in_year(self, year):
        """This request's working days that fall inside `year`."""
        return working_days_in_year(self, year)

    def spans_two_years(self):
        return self.start_date.year != self.end_date.year
    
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

    #: Kept as an alias so existing imports keep working.
    ACTION_CHOICES = AuditAction.choices

    leave_request = models.ForeignKey(
        LeaveRequest,
        on_delete=models.CASCADE,
        related_name='audit_logs'
    )
    action = models.CharField(max_length=50, choices=AuditAction.choices)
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


def working_days_in_year(leave_request, year):
    """
    Working days of `leave_request` that fall inside the calendar `year`.

    Clipping the request to the year's boundaries is what makes a leave
    straddling 31 December count against each year's entitlement for the
    days actually taken in it.

    A request that lies inside a single year keeps the `number_of_days`
    recorded when it was submitted. Recomputing it would silently restate
    past totals whenever the holiday table changes — adding a public
    holiday for next year would give everyone a day back on leave already
    taken and approved years ago. Only a request that really spans two
    years has to be recounted, because no stored figure says how it
    splits.
    """
    start = max(leave_request.start_date, date(year, 1, 1))
    end = min(leave_request.end_date, date(year, 12, 31))

    if end < start:
        return 0

    if not leave_request.spans_two_years() and leave_request.number_of_days:
        return leave_request.number_of_days

    return calculate_leave_days(start, end)


def requests_overlapping_year(queryset, year):
    """
    Narrow `queryset` to the requests touching `year` at all.

    Filtering on `start_date__year` misses a request that began in
    December and runs into January.
    """
    return queryset.filter(
        start_date__lte=date(year, 12, 31),
        end_date__gte=date(year, 1, 1),
    )


def total_working_days_in_year(requests, year):
    """Sum of the working days those requests place inside `year`."""
    return sum(working_days_in_year(req, year) for req in requests)
