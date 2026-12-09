"""
Shared view plumbing: the role decorator and the review-screen context.

The logger is named explicitly rather than taken from __name__ so that
every module of this package logs under one name, which settings.LOGGING
routes to logs/app.log and the tests assert on.
"""

import logging
from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect

from ..models import LeaveRequest, LeaveStatus, Role
from ..services.balance import working_days_in_year

#: Unexpected failures that must not pass unnoticed (see settings.LOGGING).
logger = logging.getLogger('leave_management.views')

#: Who did what to whom: authentication, accounts, roles, balances.
security_logger = logging.getLogger('security')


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
    days = (
        working_days_in_year(leave_request, year)
        or leave_request.number_of_days
    )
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
        )
        .exclude(id=leave_request.id)
        .select_related('user'),
    }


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
                user.username,
                user.role,
                view_func.__name__,
                '|'.join(allowed),
            )
            return redirect('dashboard')

        return wrapper

    return decorator
