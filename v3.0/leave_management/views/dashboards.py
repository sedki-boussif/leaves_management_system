"""Role dashboards: routing, employee, RH and Directeur Général."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from ..models import LeaveRequest, LeaveStatus, Role, User
from ..services.balance import balances_for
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
