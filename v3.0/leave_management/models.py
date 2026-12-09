# leave_management/models.py


from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Department(models.Model):
    """
    A service: Formation, Administration, Comptabilité…

    It exists so that a leave conflict can be judged against the people
    who actually cover for each other (brief: "conflicts count only
    colleagues of the same service"). The conflict logic itself arrives in
    4c; this phase only records which service each person belongs to.
    """

    name = models.CharField(
        max_length=100, unique=True, verbose_name="Nom du service"
    )

    class Meta:
        db_table = 'departments'
        ordering = ['name']
        verbose_name = "Service"
        verbose_name_plural = "Services"

    def __str__(self):
        return self.name


class NotificationPreference(models.TextChoices):
    """
    How often someone wants to hear about requests needing their decision.

    Per request is the default. The daily summary itself is built in 4d;
    this phase stores the choice so people can set it beforehand.
    """

    EACH = 'EACH', 'À chaque demande'
    DAILY = 'DAILY', 'Résumé quotidien (08:00)'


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


#: How each status is shown in the interface: one mapping, used by the
#: `status_badge` template tag and by nothing else directly.
#:
#: The labels here are the ones from docs/design/DESIGN_BRIEF.md and are
#: deliberately NOT the same as LeaveStatus.label. The enum labels are what
#: `get_status_display()` renders, which is the wording in the notification
#: e-mails and in the Django admin; the brief's wording is shorter and
#: written for a badge ("Chez le DG" rather than "Approuvé RH - En attente
#: CEO"). Changing the enum labels would silently reword every e-mail, so
#: the two stay separate until that is a deliberate decision.
#:
#: `tone` is the CSS modifier (badge-status--<tone>) and the token family in
#: app.css. `icon` is a Bootstrap Icons name, without the bi- prefix.
STATUS_PRESENTATION = {
    LeaveStatus.PENDING: {
        'label': 'En attente RH',
        'tone': 'pending',
        'icon': 'hourglass-split',
    },
    LeaveStatus.HR_APPROVED: {
        'label': 'Chez le DG',
        'tone': 'hr-ok',
        'icon': 'send',
    },
    LeaveStatus.APPROVED: {
        'label': 'Approuvé',
        'tone': 'approved',
        'icon': 'check-circle',
    },
    LeaveStatus.REJECTED_BY_HR: {
        'label': 'Refusé (RH)',
        'tone': 'rejected',
        'icon': 'x-circle',
    },
    LeaveStatus.REJECTED_BY_CEO: {
        'label': 'Refusé (DG)',
        'tone': 'rejected',
        'icon': 'x-circle',
    },
    LeaveStatus.CANCELLED: {
        'label': 'Annulé',
        'tone': 'cancelled',
        'icon': 'slash-circle',
    },
}


def status_presentation(status):
    """
    The label, tone and icon for `status`.

    An unknown value falls back to the cancelled tone with the raw value
    as its label: a badge that reads oddly is better than a 500 on a page
    because a status was added to the enum and not to the mapping.
    """
    known = STATUS_PRESENTATION.get(status)
    if known is not None:
        return known
    return {
        'label': str(status),
        'tone': 'cancelled',
        'icon': 'question-circle',
    }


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
        help_text="Droit aux congés annuels en jours",
    )

    #: SET_NULL, not CASCADE: deleting a service must never delete the
    #: people in it. Nullable because every existing account has none.
    department = models.ForeignKey(
        'Department',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='members',
        verbose_name="Service",
        help_text="Sert à repérer les absences simultanées dans un service",
    )

    notification_preference = models.CharField(
        max_length=10,
        choices=NotificationPreference.choices,
        default=NotificationPreference.EACH,
        verbose_name="Notifications",
        help_text="À chaque demande, ou un seul résumé par jour",
    )

    class Meta:
        db_table = 'users'
        indexes = [
            # Every dashboard and every report starts with
            # role='EMPLOYEE'.
            models.Index(fields=['role'], name='user_role_idx'),
        ]

    def __str__(self):
        return f"{self.get_full_name()} ({self.username})"

    # The balance arithmetic lives in services.balance. These stay as
    # methods and properties because the templates and the admin read
    # them as attributes; the import is deferred to the call because the
    # service imports this module.

    def used_days_in_year(self, year):
        """Approved leave days charged to `year`."""
        from .services import balance

        return balance.used_days_in_year(self, year)

    def pending_days_in_year(self, year):
        """Days committed to requests still awaiting a decision."""
        from .services import balance

        return balance.pending_days_in_year(self, year)

    def balance_adjustment_in_year(self, year):
        """Sum of the HR balance corrections for `year` (may be negative)."""
        from .services import balance

        return balance.balance_adjustment_in_year(self, year)

    def remaining_days_in_year(self, year):
        """Entitlement plus adjustments, less the approved leave of `year`."""
        from .services import balance

        return balance.remaining_days_in_year(self, year)

    def available_days_in_year(self, year):
        """What the employee may still ask for in `year`."""
        from .services import balance

        return balance.available_days_in_year(self, year)

    @property
    def used_days(self):
        """Approved leave days for the current year."""
        return self.used_days_in_year(timezone.localdate().year)

    @property
    def pending_days(self):
        """Days awaiting an RH or CEO decision, for the current year."""
        return self.pending_days_in_year(timezone.localdate().year)

    @property
    def balance_adjustment(self):
        """HR balance corrections for the current year (can be negative)."""
        return self.balance_adjustment_in_year(timezone.localdate().year)

    @property
    def remaining_days(self):
        """Remaining days once approved leave and adjustments are applied."""
        return self.remaining_days_in_year(timezone.localdate().year)

    @property
    def available_days(self):
        """The remaining balance less the days already under review."""
        return self.available_days_in_year(timezone.localdate().year)


class Holiday(models.Model):
    """Public holidays that are excluded from leave calculations"""

    date = models.DateField(unique=True)
    description = models.CharField(max_length=200)
    is_recurring = models.BooleanField(default=False)  # NEW FIELD
    month = models.IntegerField(null=True, blank=True)  # NEW FIELD
    day = models.IntegerField(null=True, blank=True)  # NEW FIELD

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
        User, on_delete=models.CASCADE, related_name='leave_requests'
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
        verbose_name="Examiné par (RH)",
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
        verbose_name="Décision par (CEO)",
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
        related_name='decisions_made',
    )

    class Meta:
        db_table = 'leave_requests'
        ordering = ['-submitted_at']
        indexes = [
            # The dashboards filter on status alone: PENDING for the RH
            # queue, HR_APPROVED for the CEO's.
            models.Index(fields=['status'], name='leave_status_idx'),
            # Per-employee balance: used, pending, overlap. The implicit
            # index on user_id alone cannot serve the status half.
            models.Index(
                fields=['user', 'status'], name='leave_user_status_idx'
            ),
            # Overlap checks and "which requests touch this year", both
            # of which bound start_date above and end_date below.
            models.Index(
                fields=['start_date', 'end_date'], name='leave_dates_idx'
            ),
            # « Congés à venir »: APPROVED from today onwards, ordered by
            # start_date, which this index can satisfy without a sort.
            models.Index(
                fields=['status', 'start_date'],
                name='leave_status_start_idx',
            ),
        ]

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

    def working_days_in_year(self, year, holidays=None):
        """This request's working days that fall inside `year`."""
        from .services import balance

        return balance.working_days_in_year(self, year, holidays)

    def spans_two_years(self):
        return self.start_date.year != self.end_date.year

    def clean(self):
        """Validate the leave request"""
        from django.core.exceptions import ValidationError

        if self.start_date and self.end_date:
            if self.end_date < self.start_date:
                raise ValidationError("End date must be after start date")

            # Calculate business days
            calculated_days = calculate_leave_days(
                self.start_date, self.end_date
            )
            if calculated_days <= 0:
                raise ValidationError(
                    "Leave request must include at least one working day"
                )


class AuditLog(models.Model):
    """Audit trail for leave request decisions"""

    #: Kept as an alias so existing imports keep working.
    ACTION_CHOICES = AuditAction.choices

    leave_request = models.ForeignKey(
        LeaveRequest, on_delete=models.CASCADE, related_name='audit_logs'
    )
    action = models.CharField(max_length=50, choices=AuditAction.choices)
    performed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True
    )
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
        verbose_name="Employé",
    )
    year = models.IntegerField(verbose_name="Année")
    days = models.IntegerField(
        verbose_name="Jours ajustés",
        help_text="Positif pour ajouter des jours, négatif pour en retirer",
    )
    reason = models.TextField(verbose_name="Motif")
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='adjustments_made',
        verbose_name="Effectué par",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'leave_adjustments'
        ordering = ['-created_at']
        indexes = [
            # Balance corrections are always read for one employee and
            # one year.
            models.Index(fields=['user', 'year'], name='adjust_user_year_idx'),
        ]
        verbose_name = "Ajustement de solde"
        verbose_name_plural = "Ajustements de solde"

    def __str__(self):
        sign = '+' if self.days >= 0 else ''
        return f"{self.user.username} {self.year}: {sign}{self.days} jours"


# The working-day and year-clipping helpers moved to services.balance.
# They are re-exported here because `from .models import
# calculate_leave_days` reads naturally at the call sites and the public
# name has not changed.


def calculate_leave_days(start_date, end_date, holidays=None):
    """See services.balance.calculate_leave_days."""
    from .services import balance

    return balance.calculate_leave_days(start_date, end_date, holidays)


def working_days_in_year(leave_request, year, holidays=None):
    """See services.balance.working_days_in_year."""
    from .services import balance

    return balance.working_days_in_year(leave_request, year, holidays)


def requests_overlapping_year(queryset, year):
    """See services.balance.requests_overlapping_year."""
    from .services import balance

    return balance.requests_overlapping_year(queryset, year)


def total_working_days_in_year(requests, year, holidays=None):
    """See services.balance.total_working_days_in_year."""
    from .services import balance

    return balance.total_working_days_in_year(requests, year, holidays)


class EmailOutbox(models.Model):
    """
    One notification waiting to be sent, or already dealt with.

    Notifications are not sent during the web request. A row is written
    here inside the same transaction as the decision that caused it, and
    a systemd timer drains the queue once a minute by running
    `manage.py send_queued_emails`.

    Two things fall out of that. An approval is never slowed down or
    rolled back by a slow or broken SMTP server. And because the row is
    written in the same transaction, a decision that rolls back takes its
    notification with it: there is no window in which the e-mail survives
    the thing it announces.
    """

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'En attente'
        SENDING = 'SENDING', 'Envoi en cours'
        SENT = 'SENT', 'Envoyé'
        FAILED = 'FAILED', 'Échec définitif'

    #: Recipients, one address per line. A list rather than a single
    #: address because one notification often goes to every RH at once,
    #: and they belong together: either all of them are told or none is.
    to = models.TextField(verbose_name="Destinataires")
    subject = models.CharField(max_length=255, verbose_name="Sujet")
    body = models.TextField(verbose_name="Corps du message")

    #: Which notification this is, for the logs and the admin list.
    label = models.CharField(
        max_length=100, blank=True, default='', verbose_name="Type"
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="État",
    )
    attempts = models.PositiveSmallIntegerField(
        default=0, verbose_name="Tentatives"
    )
    last_error = models.TextField(
        blank=True, default='', verbose_name="Dernière erreur"
    )

    created_at = models.DateTimeField(
        auto_now_add=True, verbose_name="Créé le"
    )
    #: When the next attempt becomes due. Pushed back after a failure so
    #: a dead SMTP server is not hammered every minute.
    next_attempt_at = models.DateTimeField(
        default=timezone.now, verbose_name="Prochaine tentative"
    )
    sent_at = models.DateTimeField(
        null=True, blank=True, verbose_name="Envoyé le"
    )

    class Meta:
        db_table = 'email_outbox'
        ordering = ['-created_at']
        verbose_name = "Email en attente"
        verbose_name_plural = "Emails en attente"
        indexes = [
            # The only hot query: what is due to be sent right now.
            models.Index(
                fields=['status', 'next_attempt_at'],
                name='outbox_status_due_idx',
            ),
        ]

    def __str__(self):
        return f"[{self.get_status_display()}] {self.subject}"

    @property
    def recipients(self):
        """The address list, as a list."""
        return [line.strip() for line in self.to.splitlines() if line.strip()]

    @classmethod
    def queue(cls, subject, body, recipients, label=''):
        """
        Add one message to the queue.

        Returns the row, or None when there is nobody to send to — which
        is not an error: an installation with no CEO e-mail address on
        file simply has nobody to notify.
        """
        addresses = [address for address in recipients if address]
        if not addresses:
            return None

        return cls.objects.create(
            to='\n'.join(addresses),
            subject=subject,
            body=body,
            label=label,
        )
