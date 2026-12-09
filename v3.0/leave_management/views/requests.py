"""Submitting and cancelling a leave request."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import LeaveRequestForm
from ..models import LeaveRequest
from ..services import workflow
from ..services.balance import balance_summary, calculate_leave_days


@login_required
def submit_leave_request(request):
    """Employee submits a new leave request"""
    if request.method == 'POST':
        form = LeaveRequestForm(request.POST, user=request.user)

        if form.is_valid():
            leave_request = form.save(commit=False)
            leave_request.user = request.user
            leave_request.number_of_days = calculate_leave_days(
                leave_request.start_date, leave_request.end_date
            )

            try:
                workflow.submit(request.user, leave_request)
            except workflow.TransitionRefused as refusal:
                messages.error(request, str(refusal))
            else:
                messages.success(
                    request,
                    "Demande de congé soumise avec succès! "
                    "Elle sera examinée par les RH.",
                )
                return redirect('dashboard')
    else:
        form = LeaveRequestForm(user=request.user)

    return render(
        request,
        'leave_management/submit_request.html',
        {
            'form': form,
            'balance': balance_summary(request.user),
        },
    )


@login_required
@require_POST
def cancel_leave_request(request, request_id):
    """Employee cancels their own pending/HR-approved request"""
    # get_object_or_404 first, so an id belonging to somebody else is a
    # 404 rather than a refusal message.
    get_object_or_404(LeaveRequest, id=request_id, user=request.user)

    try:
        workflow.cancel(request_id, request.user)
    except workflow.TransitionRefused as refusal:
        messages.error(request, str(refusal))
    else:
        messages.success(request, "Demande de congé annulée.")

    return redirect('dashboard')
