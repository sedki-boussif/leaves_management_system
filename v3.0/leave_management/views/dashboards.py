"""Role dashboards: routing, employee, RH and Directeur Général."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from ..models import LeaveRequest, LeaveStatus, Role
from ..services import people
from ..services.balance import balance_summary, balances_for
from .common import role_required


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
    """
    Accueil: the balance, the next leave, and the last three requests.

    Everything an employee opens the application for, in the order they
    look for it (mockups/Employee_Home_Phone.html). The whole list is
    "Mes demandes"; this page deliberately stops at three.
    """
    user = request.user

    # One balance query set for the whole page instead of five property
    # calls, each of which issued its own queries.
    figures = balance_summary(user)

    # The note under the balance card. Built here rather than with an
    # {% if %} chain in the template, and kept as whole sentences so the
    # French reads properly.
    adjustment_note = ''
    if figures['adjustment']:
        sign = '+' if figures['adjustment'] > 0 else ''
        adjustment_note = (
            f"dont {sign}{figures['adjustment']} j d'ajustement RH"
        )

    pending_note = ''
    if figures['pending']:
        pending_note = f"dont {figures['pending']} en attente de validation"

    # The next approved leave, for "Prochain congé : lun. 28 déc. · dans
    # 19 jours". A leave that has already started counts: somebody on
    # leave today should not be told their next one is in three months.
    today = timezone.localdate()
    next_leave = (
        user.leave_requests.filter(
            status=LeaveStatus.APPROVED, end_date__gte=today
        )
        .order_by('start_date')
        .first()
    )

    context = {
        'user': user,
        'balance': figures,
        'entitlement': figures['entitlement'],
        'adjustment': figures['adjustment'],
        'used_days': figures['used'],
        'remaining_days': figures['remaining'],
        # Days already committed to requests under review, and what is
        # therefore still available to request.
        'pending_days': figures['pending'],
        'available_days': figures['available'],
        'adjustment_note': adjustment_note,
        'pending_note': pending_note,
        'today': today,
        'next_leave': next_leave,
        # select_related so each card can name the RH and the DG without
        # a query of its own.
        'leave_requests': user.leave_requests.select_related(
            'hr_reviewed_by', 'ceo_decision_by'
        ).order_by('-submitted_at', '-pk')[:3],
        'request_count': user.leave_requests.count(),
    }

    return render(request, 'leave_management/employee_dashboard.html', context)


@login_required
@role_required(Role.HR)
def hr_dashboard(request):
    """HR dashboard showing pending requests and team overview"""
    # select_related('user'): both lists render the employee's name, and
    # hr_approved_requests also names the RH who reviewed it.
    pending_requests = (
        LeaveRequest.objects.filter(status=LeaveStatus.PENDING)
        .select_related('user')
        .order_by('submitted_at')
    )

    hr_approved_requests = (
        LeaveRequest.objects.filter(status=LeaveStatus.HR_APPROVED)
        .select_related('user', 'hr_reviewed_by')
        .order_by('hr_reviewed_at')
    )

    employees = list(people.employees_by_name())

    # One grouped query for the whole team instead of four per employee.
    # This is what took the page from 193 queries at 30 employees to a
    # fixed handful; see services.balance.balances_for.
    balances = balances_for(employees)

    employee_stats = [
        {
            'id': emp.id,
            'name': emp.get_full_name(),
            'email': emp.email,
            'entitlement': balances[emp.pk]['entitlement'],
            'adjustment': balances[emp.pk]['adjustment'],
            'used': balances[emp.pk]['used'],
            'remaining': balances[emp.pk]['remaining'],
            'pending': balances[emp.pk]['pending'],
            'available': balances[emp.pk]['available'],
        }
        for emp in employees
    ]

    upcoming_leaves = (
        LeaveRequest.objects.filter(
            status=LeaveStatus.APPROVED, start_date__gte=timezone.localdate()
        )
        .select_related('user')
        .order_by('start_date')[:10]
    )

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
    today = timezone.localdate()

    # The main list shows the employee and the RH who reviewed it.
    pending_ceo_requests = (
        LeaveRequest.objects.filter(status=LeaveStatus.HR_APPROVED)
        .select_related('user', 'hr_reviewed_by')
        .order_by('hr_reviewed_at')
    )

    decided_by_me = LeaveRequest.objects.filter(
        ceo_decision_by=request.user
    ).select_related('user')

    recently_approved = decided_by_me.filter(
        status=LeaveStatus.APPROVED
    ).order_by('-ceo_decision_at')[:5]

    recently_rejected = decided_by_me.filter(
        status=LeaveStatus.REJECTED_BY_CEO
    ).order_by('-ceo_decision_at')[:5]

    upcoming_leaves = (
        LeaveRequest.objects.filter(
            status=LeaveStatus.APPROVED, start_date__gte=today
        )
        .select_related('user')
        .order_by('start_date')[:10]
    )

    context = {
        'hr_approved_requests': pending_ceo_requests,
        'recently_approved': recently_approved,
        'recently_rejected': recently_rejected,
        'total_employees': people.employees().count(),
        'requests_pending': pending_ceo_requests.count(),
        'requests_approved_today': LeaveRequest.objects.filter(
            status=LeaveStatus.APPROVED,
            ceo_decision_at__date=today,
        ).count(),
        'upcoming_leaves': upcoming_leaves,
    }

    return render(request, 'leave_management/ceo_dashboard.html', context)
