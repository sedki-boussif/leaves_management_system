"""Accounts, entitlements and balance corrections."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import (
    EmployeeEntitlementForm,
    LeaveBalanceForm,
    UserEditForm,
    UserRegistrationForm,
)
from ..models import PRIVILEGED_ROLES, LeaveAdjustment, Role, User
from ..services.balance import balances_for
from .common import role_required, security_logger


@login_required
@role_required(Role.HR, Role.CEO)
def manage_users(request):
    """Display all users"""
    users = list(
        User.objects.filter(is_superuser=False).order_by(
            'role', 'last_name', 'first_name'
        )
    )

    # The template shows each account's remaining balance and its HR
    # adjustment. Reading them through the model properties cost four
    # queries per row — 290 for 30 accounts — because the template asks
    # for remaining_days three times and balance_adjustment twice. One
    # grouped query covers the whole list; `user.balance` below is what
    # the template reads.
    balances = balances_for(users)
    for user in users:
        user.balance = balances[user.pk]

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
                request.user.username,
                user.username,
                user.role,
                user.leave_entitlement,
            )

            messages.success(
                request,
                f"Utilisateur {user.get_full_name()} créé avec succès!",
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
        messages.error(
            request, "Ce compte administrateur ne peut pas être modifié."
        )
        return redirect('manage_users')

    # An RH or a Directeur Général administers employees only. Letting one
    # edit another privileged account means changing its username and
    # e-mail, which is most of the way to taking it over.
    if user.role in PRIVILEGED_ROLES and not request.user.is_superuser:
        messages.error(
            request,
            "Seul un administrateur peut modifier un compte RH ou "
            "Directeur Général.",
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
                    request.user.username,
                    user.username,
                    '; '.join(changes),
                )
            if before['role'] != user.role:
                security_logger.warning(
                    "ROLE_CHANGED actor=%s target=%s old=%s new=%s",
                    request.user.username,
                    user.username,
                    before['role'],
                    user.role,
                )

            messages.success(
                request,
                f"Utilisateur {user.get_full_name()} mis à jour avec succès!",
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
        messages.error(
            request, "Vous ne pouvez pas supprimer votre propre compte."
        )
        return redirect('manage_users')

    if user.is_superuser:
        messages.error(
            request, "Ce compte administrateur ne peut pas être supprimé."
        )
        return redirect('manage_users')

    if user.role in PRIVILEGED_ROLES and not request.user.is_superuser:
        messages.error(
            request,
            "Seul un administrateur peut supprimer un compte RH ou "
            "Directeur Général.",
        )
        return redirect('manage_users')

    user_name = user.get_full_name()
    security_logger.warning(
        "USER_DELETED actor=%s target=%s role=%s requests=%s",
        request.user.username,
        user.username,
        user.role,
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
                    request.user.username,
                    user.username,
                    previous,
                    user.leave_entitlement,
                )

            messages.success(
                request,
                f"Droits de congé pour {user.get_full_name()} mis à jour!",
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
                request.user.username,
                employee.username,
                current_year,
                delta,
                previous_balance,
                previous_balance + delta,
                form.cleaned_data['reason'][:200],
            )

            messages.success(
                request,
                f"Solde de {employee.get_full_name()} mis à jour : "
                f"{previous_balance} → {previous_balance + delta} jours "
                f"({'+' if delta > 0 else ''}{delta}).",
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
