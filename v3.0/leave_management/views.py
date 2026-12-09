# leave_management/views.py

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from django.db import connection, transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.views.decorators.http import require_POST
from functools import wraps
import logging

from .models import (
    LeaveRequest, Holiday, User, AuditLog, LeaveAdjustment,
    calculate_leave_days, working_days_in_year,
    ACTIVE_STATUSES, PENDING_STATUSES,
    AuditAction, LeaveStatus, Role,
)
from .forms import (
    LeaveRequestForm, HRReviewForm, CEODecisionForm,
    HolidayForm, EmployeeEntitlementForm, UserRegistrationForm,
    LeaveBalanceForm, UserEditForm, PRIVILEGED_ROLES
)
from .pdf_reports import AnnualReportPDF  # generate_employee_report removed

#: Unexpected failures that must not pass unnoticed (see settings.LOGGING).
logger = logging.getLogger(__name__)

#: Who did what to whom: authentication, accounts, roles, balances.
security_logger = logging.getLogger('security')


def lock_rows(queryset):
    """
    Add FOR UPDATE to `queryset` where the database supports it.

    PostgreSQL, which runs in production, takes a real row lock so two
    people cannot decide on the same request at once. SQLite — used by
    the test run, see USE_SQLITE in settings — has no
    SELECT ... FOR UPDATE and would raise NotSupportedError; it
    serialises writes on its own, so skipping the clause there is safe.
    """
    if connection.features.has_select_for_update:
        return queryset.select_for_update()
    return queryset


def balance_summary(user, year=None):
    """
    The figures shown to an employee before they ask for leave.

    `available` is what may still be requested: the remaining balance
    less whatever is already waiting for an RH or CEO decision.
    """
    year = year or timezone.localdate().year
    return {
        'year': year,
        'entitlement': user.leave_entitlement,
        'adjustment': user.balance_adjustment_in_year(year),
        'used': user.used_days_in_year(year),
        'remaining': user.remaining_days_in_year(year),
        'pending': user.pending_days_in_year(year),
        'available': user.available_days_in_year(year),
    }


def locked_request(request_id, expected_status):
    """
    Fetch a leave request with its row locked, or None if somebody else
    has already moved it on.

    Must be called inside transaction.atomic(). Re-reading the status
    under the lock is the whole point: two people opening the same
    request and both pressing Approuver used to produce two decisions on
    one request, the second silently overwriting the first.
    """
    leave_request = lock_rows(
        LeaveRequest.objects.filter(id=request_id)
    ).first()

    if leave_request is None or leave_request.status != expected_status:
        return None
    return leave_request


def review_context(leave_request):
    """
    Figures and warnings shown to the RH and the CEO on a review screen.

    The balance is re-read here, at decision time: an employee's other
    requests may have been approved, or their balance adjusted, since
    this one was submitted. The decision stays with the RH and the CEO —
    an insufficient balance is a red warning, never a refusal.
    """
    employee = leave_request.user
    year = leave_request.start_date.year
    days = working_days_in_year(leave_request, year) or leave_request.number_of_days
    remaining = employee.remaining_days_in_year(year)

    return {
        'employee': employee,
        'employee_stats': {
            'entitlement': employee.leave_entitlement,
            'adjustment': employee.balance_adjustment_in_year(year),
            'used': employee.used_days_in_year(year),
            'remaining': remaining,
            'pending': employee.pending_days_in_year(year),
            'available': employee.available_days_in_year(year),
        },
        'days_charged': days,
        'remaining_after': remaining - days,
        'balance_year': year,
        'spans_two_years': leave_request.spans_two_years(),
        'recent_leaves': LeaveRequest.objects.filter(
            user=employee, status=LeaveStatus.APPROVED
        ).order_by('-start_date')[:5],
        'conflicting_leaves': LeaveRequest.objects.filter(
            status__in=[LeaveStatus.APPROVED, LeaveStatus.HR_APPROVED],
            start_date__lte=leave_request.end_date,
            end_date__gte=leave_request.start_date,
        ).exclude(id=leave_request.id).select_related('user'),
    }


def find_overlapping_requests(user, start_date, end_date, exclude_pk=None):
    """
    The employee's own requests whose dates overlap [start_date, end_date].

    Two requests covering the same day are always a mistake — a double
    booking that would be charged twice to the balance — so a new one is
    refused rather than left for the RH to notice.
    """
    overlapping = LeaveRequest.objects.filter(
        user=user,
        status__in=ACTIVE_STATUSES,
        start_date__lte=end_date,
        end_date__gte=start_date,
    )
    if exclude_pk is not None:
        overlapping = overlapping.exclude(pk=exclude_pk)
    return overlapping.order_by('start_date')


# ==================== DECORATORS ====================

#: Message shown when a role is not allowed through, by required role set.
ROLE_REFUSAL_MESSAGES = {
    (Role.HR,): "Accès réservé aux RH.",
    (Role.CEO,): "Accès réservé au Directeur Général.",
    (Role.HR, Role.CEO): "Accès réservé aux RH et au Directeur Général.",
}


def role_required(*roles):
    """
    Restrict a view to the given roles.

        @login_required
        @role_required(Role.HR)
        def hr_dashboard(request): ...

    A superuser always passes. That is not a convenience: `createsuperuser`
    gives the new account the default role EMPLOYEE, so before this the
    superuser was sent by `dashboard` to the HR dashboard, refused there
    for not being HR, and sent back to `dashboard` — an endless redirect
    that locked the administrator out of the whole application.

    `functools.wraps` keeps the view's name and docstring, which URL
    resolution error messages and the admin rely on.
    """
    allowed = tuple(roles)

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if user.is_superuser or user.role in allowed:
                return view_func(request, *args, **kwargs)

            messages.error(
                request,
                ROLE_REFUSAL_MESSAGES.get(
                    allowed, "Vous n'avez pas accès à cette page."
                ),
            )
            security_logger.info(
                "ACCESS_DENIED user=%s role=%s view=%s required=%s",
                user.username, user.role, view_func.__name__,
                '|'.join(allowed),
            )
            return redirect('dashboard')

        return wrapper

    return decorator


# ==================== DASHBOARD VIEWS ====================

@login_required
def dashboard(request):
    """Route to appropriate dashboard based on role"""
    if request.user.is_superuser:
        return redirect('hr_dashboard')
    elif request.user.role == Role.HR:
        return redirect('hr_dashboard')
    elif request.user.role == Role.CEO:
        return redirect('ceo_dashboard')
    else:
        return redirect('employee_dashboard')


@login_required
def employee_dashboard(request):
    """Employee dashboard showing leave balance and requests"""
    user = request.user
    requests = user.leave_requests.all()
    
    upcoming_leaves = user.leave_requests.filter(
        status=LeaveStatus.APPROVED,
        start_date__gte=timezone.localdate()
    ).order_by('start_date')
    
    context = {
        'user': user,
        'entitlement': user.leave_entitlement,
        'adjustment': user.balance_adjustment,
        'used_days': user.used_days,
        'remaining_days': user.remaining_days,
        # Days already committed to requests under review, and what is
        # therefore still available to request.
        'pending_days': user.pending_days,
        'available_days': user.available_days,
        'leave_requests': requests,
        'upcoming_leaves': upcoming_leaves,
    }
    
    return render(request, 'leave_management/employee_dashboard.html', context)


@login_required
@role_required(Role.HR)
def hr_dashboard(request):
    """HR dashboard showing pending requests and team overview"""
    pending_requests = LeaveRequest.objects.filter(
        status=LeaveStatus.PENDING
    ).order_by('submitted_at')
    
    hr_approved_requests = LeaveRequest.objects.filter(
        status=LeaveStatus.HR_APPROVED
    ).order_by('hr_reviewed_at')
    
    employees = User.objects.filter(role=Role.EMPLOYEE).order_by('last_name', 'first_name')
    
    employee_stats = []
    for emp in employees:
        employee_stats.append({
            'id': emp.id,
            'name': emp.get_full_name(),
            'email': emp.email,
            'entitlement': emp.leave_entitlement,
            'adjustment': emp.balance_adjustment,
            'used': emp.used_days,
            'remaining': emp.remaining_days,
        })
    
    upcoming_leaves = LeaveRequest.objects.filter(
        status=LeaveStatus.APPROVED,
        start_date__gte=timezone.localdate()
    ).order_by('start_date')[:10]
    
    context = {
        'pending_requests': pending_requests,
        'hr_approved_requests': hr_approved_requests,
        'employee_stats': employee_stats,
        'upcoming_leaves': upcoming_leaves,
    }
    
    return render(request, 'leave_management/hr_dashboard.html', context)


@login_required
@role_required(Role.CEO)
def ceo_dashboard(request):
    """CEO dashboard showing requests approved by HR"""
    pending_ceo_requests = LeaveRequest.objects.filter(
        status=LeaveStatus.HR_APPROVED
    ).order_by('hr_reviewed_at')
    
    recent_decisions = LeaveRequest.objects.filter(
        status__in=[LeaveStatus.APPROVED, LeaveStatus.REJECTED_BY_CEO],
        ceo_decision_by=request.user
    ).order_by('-ceo_decision_at')[:10]
    
    total_employees = User.objects.filter(role=Role.EMPLOYEE).count()
    requests_pending = pending_ceo_requests.count()
    requests_approved_today = LeaveRequest.objects.filter(
        status=LeaveStatus.APPROVED,
        ceo_decision_at__date=timezone.localdate()
    ).count()
    
    upcoming_leaves = LeaveRequest.objects.filter(
        status=LeaveStatus.APPROVED,
        start_date__gte=timezone.localdate()
    ).order_by('start_date')[:10]
    
    recently_approved = LeaveRequest.objects.filter(
        status=LeaveStatus.APPROVED,
        ceo_decision_by=request.user
    ).order_by('-ceo_decision_at')[:5]
    
    recently_rejected = LeaveRequest.objects.filter(
        status=LeaveStatus.REJECTED_BY_CEO,
        ceo_decision_by=request.user
    ).order_by('-ceo_decision_at')[:5]
    
    context = {
        'hr_approved_requests': pending_ceo_requests,
        'recently_approved': recently_approved,
        'recently_rejected': recently_rejected,
        'total_employees': total_employees,
        'requests_pending': requests_pending,
        'requests_approved_today': requests_approved_today,
        'upcoming_leaves': upcoming_leaves,
    }
    
    return render(request, 'leave_management/ceo_dashboard.html', context)


# ==================== LEAVE REQUEST SUBMISSION ====================

@login_required
def submit_leave_request(request):
    """Employee submits a new leave request"""
    if request.method == 'POST':
        form = LeaveRequestForm(request.POST)
        
        if form.is_valid():
            leave_request = form.save(commit=False)
            leave_request.user = request.user
            leave_request.number_of_days = calculate_leave_days(
                leave_request.start_date,
                leave_request.end_date
            )

            error = submit_request_atomically(request, leave_request)
            if error is None:
                send_hr_notification(leave_request)
                messages.success(
                    request,
                    "Demande de congé soumise avec succès! "
                    "Elle sera examinée par les RH."
                )
                return redirect('dashboard')

            messages.error(request, error)
    else:
        form = LeaveRequestForm()
    
    return render(request, 'leave_management/submit_request.html', {
        'form': form,
        'balance': balance_summary(request.user),
    })


def submit_request_atomically(leave_request_http, leave_request):
    """
    Save the request, or return a French explanation of why not.

    Everything happens inside one transaction with the employee's row
    locked, so two submissions sent at the same moment cannot both pass
    the balance and overlap checks on the basis of the same stale
    figures.
    """
    user = leave_request_http.user

    with transaction.atomic():
        # Locking the employee's own row is enough: every check below is
        # about that one employee's requests.
        locked_user = lock_rows(User.objects.filter(pk=user.pk)).get()

        overlapping = find_overlapping_requests(
            locked_user, leave_request.start_date, leave_request.end_date
        )
        clash = overlapping.first()
        if clash is not None:
            return (
                "Vous avez déjà une demande sur cette période : "
                f"du {clash.start_date.strftime('%d/%m/%Y')} au "
                f"{clash.end_date.strftime('%d/%m/%Y')} "
                f"({clash.get_status_display()}). "
                "Annulez-la ou choisissez d'autres dates."
            )

        # A leave straddling 31 December is charged to two entitlements,
        # so each year is checked against its own available balance.
        years = sorted({
            leave_request.start_date.year, leave_request.end_date.year
        })
        for year in years:
            needed = working_days_in_year(leave_request, year)
            if not needed:
                continue

            available = locked_user.available_days_in_year(year)
            if needed > available:
                pending = locked_user.pending_days_in_year(year)
                suffix = f" pour {year}" if len(years) > 1 else ""
                message = (
                    f"Solde insuffisant{suffix} : vous demandez {needed} "
                    f"jour(s) et votre solde disponible est de "
                    f"{available} jour(s)"
                )
                if pending:
                    message += (
                        f", dont {pending} jour(s) déjà en attente de "
                        f"validation"
                    )
                return message + "."

        leave_request.status = LeaveStatus.PENDING
        leave_request.save()

        AuditLog.objects.create(
            leave_request=leave_request,
            action=AuditAction.SUBMITTED,
            performed_by=user,
            notes=f"Demande soumise: {leave_request.number_of_days} jours"
        )

    return None


# ==================== HR REVIEW ====================

@login_required
@role_required(Role.HR)
def hr_review_request(request, request_id):
    """HR reviews a pending leave request"""
    leave_request = get_object_or_404(LeaveRequest, id=request_id)
    
    if leave_request.status != LeaveStatus.PENDING:
        messages.warning(request, "Cette demande a déjà été traitée.")
        return redirect('hr_dashboard')
    
    if request.method == 'POST':
        form = HRReviewForm(request.POST)
        
        if form.is_valid():
            decision = form.cleaned_data['decision']
            notes = form.cleaned_data['notes']

            # The status is re-read under a row lock: between loading this
            # page and pressing the button, another RH may have decided.
            with transaction.atomic():
                locked = locked_request(request_id, LeaveStatus.PENDING)
                if locked is None:
                    messages.warning(
                        request,
                        "Cette demande vient d'être traitée par quelqu'un "
                        "d'autre. Aucune modification n'a été enregistrée."
                    )
                    return redirect('hr_dashboard')

                locked.hr_reviewed_by = request.user
                locked.hr_reviewed_at = timezone.now()
                locked.hr_notes = notes if notes else ""

                if decision == 'approve':
                    locked.status = LeaveStatus.HR_APPROVED
                    action = AuditAction.HR_APPROVED
                else:
                    locked.status = LeaveStatus.REJECTED_BY_HR
                    locked.decision_at = timezone.now()
                    action = AuditAction.HR_REJECTED

                locked.save()

                AuditLog.objects.create(
                    leave_request=locked,
                    action=action,
                    performed_by=request.user,
                    notes=notes if notes else "Aucune note fournie"
                )

            # Notifications are sent after the transaction has committed,
            # so nobody is told about a decision that was rolled back.
            if decision == 'approve':
                send_ceo_notification(locked)
                send_employee_notification(
                    locked,
                    "Votre demande de congé a été approuvée par les RH et envoyée au CEO pour décision finale."
                )
                
                messages.success(
                    request,
                    f"Demande approuvée et envoyée au CEO. Employé: {locked.user.get_full_name()}"
                )
            else:
                rejection_message = "Votre demande de congé a été rejetée par les RH."
                if notes:
                    rejection_message += f"\n\nRaison: {notes}"
                
                send_employee_notification(locked, rejection_message)
                
                messages.info(
                    request,
                    f"Demande rejetée. Employé: {locked.user.get_full_name()}"
                )
            
            return redirect('hr_dashboard')
    else:
        form = HRReviewForm()
    
    context = {
        'leave_request': leave_request,
        'form': form,
        # Kept for backwards compatibility with the template.
        'employee_history': LeaveRequest.objects.filter(
            user=leave_request.user, status=LeaveStatus.APPROVED
        ).order_by('-start_date')[:5],
    }
    context.update(review_context(leave_request))
    
    return render(request, 'leave_management/hr_review_request.html', context)


# ==================== CEO DECISION ====================

@login_required
@role_required(Role.CEO)
def ceo_review_request(request, request_id):
    """CEO makes final decision on HR-approved request"""
    leave_request = get_object_or_404(LeaveRequest, id=request_id)
    
    if leave_request.status != LeaveStatus.HR_APPROVED:
        messages.warning(request, "Cette demande n'est pas en attente de votre décision.")
        return redirect('ceo_dashboard')
    
    if request.method == 'POST':
        form = CEODecisionForm(request.POST)
        
        if form.is_valid():
            decision = form.cleaned_data['decision']
            notes = form.cleaned_data['notes']

            with transaction.atomic():
                locked = locked_request(request_id, LeaveStatus.HR_APPROVED)
                if locked is None:
                    messages.warning(
                        request,
                        "Cette demande vient d'être traitée. Aucune "
                        "modification n'a été enregistrée."
                    )
                    return redirect('ceo_dashboard')

                locked.ceo_decision_by = request.user
                locked.ceo_decision_at = timezone.now()
                locked.ceo_notes = notes
                locked.decision_at = timezone.now()
                locked.decision_by = request.user

                if decision == 'approve':
                    locked.status = LeaveStatus.APPROVED
                    action = AuditAction.CEO_APPROVED
                    log_notes = notes or "Approuvé par le CEO"
                else:
                    locked.status = LeaveStatus.REJECTED_BY_CEO
                    action = AuditAction.CEO_REJECTED
                    log_notes = notes or "Rejeté par le CEO"

                locked.save()

                AuditLog.objects.create(
                    leave_request=locked,
                    action=action,
                    performed_by=request.user,
                    notes=log_notes
                )

            if decision == 'approve':
                employee_message = (
                    "Bonne nouvelle! Votre demande de congé a été approuvée "
                    "par le CEO.\n\nProfitez bien de votre congé!"
                )
                if notes:
                    employee_message += f"\n\nCommentaire du CEO : {notes}"

                send_employee_notification(locked, employee_message)
                send_hr_confirmation(locked, approved=True)
                
                messages.success(
                    request,
                    f"Demande approuvée pour {locked.user.get_full_name()}."
                )
            else:
                ceo_message = (
                    "Votre demande de congé a été rejetée par le CEO."
                )
                if notes:
                    ceo_message += f"\n\nMotif : {notes}"
                ceo_message += (
                    "\n\nVeuillez contacter les RH pour plus d'informations."
                )
                send_employee_notification(locked, ceo_message)
                send_hr_confirmation(locked, approved=False)
                
                messages.info(
                    request,
                    f"Demande rejetée pour {locked.user.get_full_name()}."
                )
            
            return redirect('ceo_dashboard')
    else:
        form = CEODecisionForm()
    
    context = {
        'leave_request': leave_request,
        'form': form,
        'employee_history': LeaveRequest.objects.filter(
            user=leave_request.user, status=LeaveStatus.APPROVED
        ).order_by('-start_date')[:10],
    }
    context.update(review_context(leave_request))
    
    return render(request, 'leave_management/ceo_review_request.html', context)


# ==================== CANCEL REQUEST ====================

@login_required
@require_POST
def cancel_leave_request(request, request_id):
    """Employee cancels their own pending/HR-approved request"""
    leave_request = get_object_or_404(
        LeaveRequest,
        id=request_id,
        user=request.user
    )
    
    if not leave_request.can_be_cancelled():
        messages.error(request, "Cette demande ne peut plus être annulée.")
        return redirect('dashboard')

    # Locked and re-checked: an employee pressing Annuler at the same
    # moment as the CEO presses Approuver must not undo an approval.
    with transaction.atomic():
        locked = lock_rows(
            LeaveRequest.objects.filter(id=request_id, user=request.user)
        ).first()

        if locked is None or not locked.can_be_cancelled():
            messages.error(request, "Cette demande ne peut plus être annulée.")
            return redirect('dashboard')

        was_reviewed_by = locked.hr_reviewed_by
        previous_status = locked.status

        locked.status = LeaveStatus.CANCELLED
        locked.decision_at = timezone.now()
        locked.save()
        
        AuditLog.objects.create(
            leave_request=locked,
            action=AuditAction.CANCELLED,
            performed_by=request.user,
            notes="Annulé par l'employé"
        )
    
    if was_reviewed_by or previous_status == LeaveStatus.HR_APPROVED:
        send_cancellation_notification(locked, previous_status=previous_status)
    
    messages.success(request, "Demande de congé annulée.")
    return redirect('dashboard')


# ==================== HOLIDAY MANAGEMENT ====================

@login_required
@role_required(Role.HR, Role.CEO)
def manage_holidays(request):
    """Manage public holidays"""
    if request.method == 'POST':
        form = HolidayForm(request.POST)
        
        if form.is_valid():
            holiday = form.save(commit=False)
            
            if holiday.is_recurring:
                holiday.month = holiday.date.month
                holiday.day = holiday.date.day
            
            holiday.save()
            messages.success(request, "Jour férié ajouté avec succès!")
            return redirect('manage_holidays')
    else:
        form = HolidayForm()
    
    holidays = Holiday.objects.all().order_by('date')
    
    context = {
        'form': form,
        'holidays': holidays,
    }
    
    return render(request, 'leave_management/manage_holidays.html', context)


@login_required
@role_required(Role.HR, Role.CEO)
@require_POST
def delete_holiday(request, holiday_id):
    """Delete a holiday"""
    holiday = get_object_or_404(Holiday, id=holiday_id)
    holiday_date = holiday.date
    holiday_desc = holiday.description
    holiday.delete()
    
    messages.success(
        request,
        f"Jour férié '{holiday_desc}' ({holiday_date}) supprimé."
    )
    return redirect('manage_holidays')


# ==================== USER MANAGEMENT ====================

@login_required
@role_required(Role.HR, Role.CEO)
def manage_users(request):
    """Display all users"""
    users = User.objects.filter(is_superuser=False).order_by('role', 'last_name', 'first_name')
    
    context = {
        'users': users,
    }
    
    return render(request, 'leave_management/manage_users.html', context)


@login_required
@role_required(Role.HR, Role.CEO)
def add_user(request):
    """Create new user"""
    if request.method == 'POST':
        # actor= decides which roles the form offers and accepts: an RH or
        # a Directeur Général may only create employees.
        form = UserRegistrationForm(request.POST, actor=request.user)
        
        if form.is_valid():
            # UserCreationForm requires password1/password2, checks that they
            # match and runs AUTH_PASSWORD_VALIDATORS against them, then hashes
            # the password in save(). There is deliberately no fallback
            # password here: an account with a password nobody chose is an
            # account anybody can guess.
            user = form.save()

            security_logger.warning(
                "USER_CREATED actor=%s target=%s role=%s entitlement=%s",
                request.user.username, user.username, user.role,
                user.leave_entitlement,
            )
            
            messages.success(
                request,
                f"Utilisateur {user.get_full_name()} créé avec succès!"
            )
            return redirect('manage_users')
    else:
        form = UserRegistrationForm(actor=request.user)
    
    return render(request, 'leave_management/add_user.html', {'form': form})


@login_required
@role_required(Role.HR, Role.CEO)
def edit_user(request, user_id):
    """Edit user information (never passwords - see UserEditForm)"""
    user = get_object_or_404(User, id=user_id)

    # The superuser account is protected here exactly as it is in delete_user:
    # without this, any HR account could rename it, set its password and sign
    # in as a full Django admin.
    if user.is_superuser:
        messages.error(request, "Ce compte administrateur ne peut pas être modifié.")
        return redirect('manage_users')

    # An RH or a Directeur Général administers employees only. Letting one
    # edit another privileged account means changing its username and
    # e-mail, which is most of the way to taking it over.
    if user.role in PRIVILEGED_ROLES and not request.user.is_superuser:
        messages.error(
            request,
            "Seul un administrateur peut modifier un compte RH ou "
            "Directeur Général."
        )
        return redirect('manage_users')

    if request.method == 'POST':
        # Captured before save(), which mutates `user` in place.
        before = {
            field: getattr(user, field)
            for field in ('username', 'email', 'role', 'leave_entitlement')
        }
        form = UserEditForm(request.POST, instance=user, actor=request.user)
        
        if form.is_valid():
            form.save()

            changes = [
                f"{field}: {before[field]} -> {getattr(user, field)}"
                for field in before
                if before[field] != getattr(user, field)
            ]
            if changes:
                security_logger.warning(
                    "USER_UPDATED actor=%s target=%s %s",
                    request.user.username, user.username, '; '.join(changes),
                )
            if before['role'] != user.role:
                security_logger.warning(
                    "ROLE_CHANGED actor=%s target=%s old=%s new=%s",
                    request.user.username, user.username,
                    before['role'], user.role,
                )

            messages.success(
                request,
                f"Utilisateur {user.get_full_name()} mis à jour avec succès!"
            )
            return redirect('manage_users')
    else:
        form = UserEditForm(instance=user, actor=request.user)
    
    context = {
        'form': form,
        'user_obj': user,
    }
    
    return render(request, 'leave_management/edit_user.html', context)


@login_required
@role_required(Role.HR, Role.CEO)
@require_POST
def delete_user(request, user_id):
    """Delete user"""
    user = get_object_or_404(User, id=user_id)
    
    if user == request.user:
        messages.error(request, "Vous ne pouvez pas supprimer votre propre compte.")
        return redirect('manage_users')

    if user.is_superuser:
        messages.error(request, "Ce compte administrateur ne peut pas être supprimé.")
        return redirect('manage_users')

    if user.role in PRIVILEGED_ROLES and not request.user.is_superuser:
        messages.error(
            request,
            "Seul un administrateur peut supprimer un compte RH ou "
            "Directeur Général."
        )
        return redirect('manage_users')
    
    user_name = user.get_full_name()
    security_logger.warning(
        "USER_DELETED actor=%s target=%s role=%s requests=%s",
        request.user.username, user.username, user.role,
        user.leave_requests.count(),
    )
    user.delete()
    
    messages.success(request, f"Utilisateur {user_name} supprimé avec succès!")
    return redirect('manage_users')


@login_required
@role_required(Role.HR, Role.CEO)
def adjust_entitlement(request, user_id):
    """Adjust employee's leave entitlement"""
    user = get_object_or_404(User, id=user_id)
    
    if request.method == 'POST':
        previous = user.leave_entitlement
        form = EmployeeEntitlementForm(request.POST, instance=user)
        
        if form.is_valid():
            form.save()

            if previous != user.leave_entitlement:
                security_logger.warning(
                    "ENTITLEMENT_CHANGED actor=%s target=%s old=%s new=%s",
                    request.user.username, user.username,
                    previous, user.leave_entitlement,
                )

            messages.success(
                request,
                f"Droits de congé pour {user.get_full_name()} mis à jour!"
            )
            return redirect('manage_users')
    else:
        form = EmployeeEntitlementForm(instance=user)
    
    context = {
        'form': form,
        'employee': user,
    }
    
    return render(request, 'leave_management/adjust_entitlement.html', context)


@login_required
@role_required(Role.HR)
def adjust_balance(request, user_id):
    """
    Adjust an employee's remaining leave balance for the current year.

    HR either sets the balance to an absolute value or adds/removes days; the
    difference is stored as a LeaveAdjustment so the annual entitlement and
    the approved requests stay untouched and every change keeps a motive and
    an author.
    """
    employee = get_object_or_404(User, id=user_id)
    current_year = timezone.localdate().year

    if request.method == 'POST':
        form = LeaveBalanceForm(request.POST, employee=employee)

        if form.is_valid():
            delta = form.cleaned_data['computed_delta']
            previous_balance = employee.remaining_days

            LeaveAdjustment.objects.create(
                user=employee,
                year=current_year,
                days=delta,
                reason=form.cleaned_data['reason'],
                created_by=request.user,
            )

            security_logger.warning(
                "BALANCE_ADJUSTED actor=%s target=%s year=%s delta=%+d "
                "old=%s new=%s reason=%s",
                request.user.username, employee.username, current_year,
                delta, previous_balance, previous_balance + delta,
                form.cleaned_data['reason'][:200],
            )

            messages.success(
                request,
                f"Solde de {employee.get_full_name()} mis à jour : "
                f"{previous_balance} → {previous_balance + delta} jours "
                f"({'+' if delta > 0 else ''}{delta})."
            )
            return redirect('hr_dashboard')
    else:
        form = LeaveBalanceForm(employee=employee)

    context = {
        'form': form,
        'employee': employee,
        'current_year': current_year,
        'entitlement': employee.leave_entitlement,
        'adjustment': employee.balance_adjustment,
        'used_days': employee.used_days,
        'remaining_days': employee.remaining_days,
        'adjustments': employee.leave_adjustments.filter(
            year=current_year
        ).select_related('created_by'),
    }

    return render(request, 'leave_management/adjust_balance.html', context)


# ==================== REPORTS ====================

@login_required
@role_required(Role.HR, Role.CEO)
def reports_page(request):
    """Reports hub"""
    current_year = timezone.localdate().year
    start_year = 2025
    end_year = current_year + 5
    years = list(range(end_year, start_year - 1, -1))
    
    employees = User.objects.filter(role=Role.EMPLOYEE).order_by('last_name', 'first_name')
    
    total_requests = LeaveRequest.objects.filter(
        start_date__year=current_year
    ).count()
    approved_requests = LeaveRequest.objects.filter(
        start_date__year=current_year,
        status=LeaveStatus.APPROVED
    ).count()
    pending_requests = LeaveRequest.objects.filter(
        status__in=PENDING_STATUSES
    ).count()
    
    context = {
        'years': years,
        'current_year': current_year,
        'employees': employees,
        'total_employees': employees.count(),
        'total_requests': total_requests,
        'approved_requests': approved_requests,
        'pending_requests': pending_requests,
    }
    
    return render(request, 'leave_management/reports.html', context)


#: Years a report may be asked for. The application started in 2025 and
#: nothing beyond a few years ahead can have any data.
REPORT_MIN_YEAR = 2020
REPORT_MAX_YEAR_OFFSET = 10


@login_required
@role_required(Role.HR, Role.CEO)
def generate_annual_report(request):
    """Generate annual PDF report — opens inline in the browser"""
    raw_year = request.GET.get('year', str(timezone.localdate().year))

    # `int(request.GET.get('year'))` raised ValueError on ?year=abc and
    # TypeError on ?year=, both of which reached the user as a bare
    # 500 page. An out-of-range year produced an empty report or, for a
    # value like 99999999, a crash inside the date arithmetic.
    try:
        year = int(raw_year)
    except (TypeError, ValueError):
        messages.error(
            request,
            f"Année invalide : « {raw_year} ». Indiquez une année sur "
            f"quatre chiffres, par exemple {timezone.localdate().year}."
        )
        return redirect('reports_page')

    max_year = timezone.localdate().year + REPORT_MAX_YEAR_OFFSET
    if not REPORT_MIN_YEAR <= year <= max_year:
        messages.error(
            request,
            f"Année hors limites : {year}. Choisissez une année entre "
            f"{REPORT_MIN_YEAR} et {max_year}."
        )
        return redirect('reports_page')

    try:
        pdf_generator = AnnualReportPDF(year=year)
        pdf_buffer = pdf_generator.generate_report(report_type='complete')
    except Exception:
        # A report that cannot be built must not look like a broken site.
        logger.exception(
            "Échec de génération du rapport annuel %s demandé par %s",
            year, request.user.username,
        )
        messages.error(
            request,
            f"Le rapport {year} n'a pas pu être généré. "
            "L'incident a été enregistré ; contactez l'administrateur si "
            "le problème persiste."
        )
        return redirect('reports_page')
    
    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    # 'inline' tells the browser to display the PDF instead of downloading it.
    # The user can then print or save it from the browser's native PDF viewer.
    response['Content-Disposition'] = f'inline; filename="rapport_annuel_{year}.pdf"'
    
    return response


# ==================== EMAIL NOTIFICATIONS ====================

def send_notification(subject, message, recipients, context=''):
    """
    Send one notification, never letting a mail problem break the flow.

    Every call used to pass fail_silently=True, which swallowed the
    exception and left no trace at all: a mistyped EMAIL_HOST_PASSWORD
    meant nobody was notified of anything and nobody knew. The failure is
    now logged to the application logger — a broken SMTP server still
    cannot block an approval, but it is visible in logs/app.log.

    Returns True when the message was handed to the mail backend.
    """
    recipients = [address for address in recipients if address]
    if not recipients:
        return False

    try:
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            recipients,
            fail_silently=False,
        )
        return True
    except Exception:
        logger.exception(
            "Échec d'envoi d'e-mail (%s) à %s",
            context or subject, ', '.join(recipients),
        )
        return False


def send_hr_notification(leave_request):
    """Notify HR when new request is submitted"""
    hr_users = User.objects.filter(role=Role.HR)
    hr_emails = [hr.email for hr in hr_users if hr.email]
    
    if not hr_emails:
        return
    
    subject = f"Nouvelle demande de congé - {leave_request.user.get_full_name()}"
    
    message = f"""
Nouvelle demande de congé à examiner :

Employé : {leave_request.user.get_full_name()}
Email : {leave_request.user.email}
Période : {leave_request.start_date.strftime('%d/%m/%Y')} au {leave_request.end_date.strftime('%d/%m/%Y')}
Nombre de jours : {leave_request.number_of_days}
Raison : {leave_request.reason or 'Non spécifiée'}

Solde de l'employé :
- Autorisé : {leave_request.user.leave_entitlement} jours
- Utilisé : {leave_request.user.used_days} jours
- Restant : {leave_request.user.remaining_days} jours

Veuillez examiner cette demande.
    """
    
    send_notification(
        subject,
        message,
        hr_emails,
        context='nouvelle demande aux RH',
    )


def send_ceo_notification(leave_request):
    """Notify CEO when HR approves a request"""
    ceo_users = User.objects.filter(role=Role.CEO)
    ceo_emails = [ceo.email for ceo in ceo_users if ceo.email]
    
    if not ceo_emails:
        return
    
    subject = f"Demande de congé à approuver - {leave_request.user.get_full_name()}"
    
    message = f"""
Une demande de congé a été approuvée par les RH et requiert votre décision finale :

Employé : {leave_request.user.get_full_name()}
Période : {leave_request.start_date.strftime('%d/%m/%Y')} au {leave_request.end_date.strftime('%d/%m/%Y')}
Nombre de jours : {leave_request.number_of_days}

=== AVIS DES RH ===
Examiné par : {leave_request.hr_reviewed_by.get_full_name()}
Date : {leave_request.hr_reviewed_at.strftime('%d/%m/%Y à %H:%M')}

Notes de faisabilité :
{leave_request.hr_notes}

==================

Solde : Restant {leave_request.user.remaining_days} jours

Veuillez prendre votre décision finale.
    """
    
    send_notification(
        subject,
        message,
        ceo_emails,
        context='demande à valider au CEO',
    )


def send_employee_notification(leave_request, custom_message):
    """Send notification to employee"""
    if not leave_request.user.email:
        return
    
    subject = f"Mise à jour de votre demande de congé"
    
    message = f"""
Cher/Chère {leave_request.user.get_full_name()},

{custom_message}

Détails de votre demande :
- Période : {leave_request.start_date.strftime('%d/%m/%Y')} au {leave_request.end_date.strftime('%d/%m/%Y')}
- Nombre de jours : {leave_request.number_of_days}
- Statut actuel : {leave_request.get_status_display()}

Connectez-vous pour voir les détails complets.
    """
    
    send_notification(
        subject,
        message,
        [leave_request.user.email],
        context="mise à jour à l'employé",
    )


def send_hr_confirmation(leave_request, approved):
    """Notify HR of CEO's final decision"""
    if not leave_request.hr_reviewed_by or not leave_request.hr_reviewed_by.email:
        return
    
    status_text = "approuvée" if approved else "rejetée"
    subject = f"Décision CEO : Demande {status_text} - {leave_request.user.get_full_name()}"
    
    message = f"""
Le CEO a pris une décision sur la demande que vous aviez approuvée :

Employé : {leave_request.user.get_full_name()}
Période : {leave_request.start_date.strftime('%d/%m/%Y')} au {leave_request.end_date.strftime('%d/%m/%Y')}

Décision CEO : {status_text.upper()}
Décidé par : {leave_request.ceo_decision_by.get_full_name()}
    """
    
    send_notification(
        subject,
        message,
        [leave_request.hr_reviewed_by.email],
        context='décision CEO aux RH',
    )


def send_cancellation_notification(leave_request, previous_status=None):
    """
    Notify HR/CEO when employee cancels request.

    `previous_status` is the status the request had before being
    cancelled. It has to be passed in: by the time this runs the status
    is already CANCELLED, so the old `status == 'HR_APPROVED'` test was
    never true and the CEO was never told about a cancellation of a
    request that was sitting on their desk.
    """
    recipients = []
    
    if leave_request.hr_reviewed_by and leave_request.hr_reviewed_by.email:
        recipients.append(leave_request.hr_reviewed_by.email)
    
    if previous_status == LeaveStatus.HR_APPROVED:
        ceo_users = User.objects.filter(role=Role.CEO)
        recipients.extend([ceo.email for ceo in ceo_users if ceo.email])
    
    if not recipients:
        return
    
    subject = f"Demande annulée - {leave_request.user.get_full_name()}"
    
    message = f"""
L'employé a annulé sa demande de congé :

Employé : {leave_request.user.get_full_name()}
Période : {leave_request.start_date.strftime('%d/%m/%Y')} au {leave_request.end_date.strftime('%d/%m/%Y')}

Cette demande n'est plus active.
    """
    
    send_notification(
        subject,
        message,
        recipients,
        context='annulation',
    )
