"""The two review screens: RH feasibility, then the CEO's decision."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from ..forms import CEODecisionForm, HRReviewForm
from ..models import LeaveRequest, LeaveStatus, Role
from ..services import workflow
from .common import review_context, role_required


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
            approve = form.cleaned_data['decision'] == 'approve'
            try:
                reviewed = workflow.hr_review(
                    request_id,
                    request.user,
                    approve=approve,
                    notes=form.cleaned_data['notes'],
                )
            except workflow.TransitionRefused as refusal:
                messages.warning(request, str(refusal))
            else:
                name = reviewed.user.get_full_name()
                if approve:
                    messages.success(
                        request,
                        f"Demande approuvée et envoyée au CEO. Employé: {name}",
                    )
                else:
                    messages.info(request, f"Demande rejetée. Employé: {name}")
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


@login_required
@role_required(Role.CEO)
def ceo_review_request(request, request_id):
    """CEO makes final decision on HR-approved request"""
    leave_request = get_object_or_404(LeaveRequest, id=request_id)

    if leave_request.status != LeaveStatus.HR_APPROVED:
        messages.warning(
            request, "Cette demande n'est pas en attente de votre décision."
        )
        return redirect('ceo_dashboard')

    if request.method == 'POST':
        form = CEODecisionForm(request.POST)

        if form.is_valid():
            approve = form.cleaned_data['decision'] == 'approve'
            try:
                decided = workflow.ceo_decide(
                    request_id,
                    request.user,
                    approve=approve,
                    notes=form.cleaned_data['notes'],
                )
            except workflow.TransitionRefused as refusal:
                messages.warning(request, str(refusal))
            else:
                name = decided.user.get_full_name()
                if approve:
                    messages.success(
                        request, f"Demande approuvée pour {name}."
                    )
                else:
                    messages.info(request, f"Demande rejetée pour {name}.")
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
