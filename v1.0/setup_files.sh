#!/bin/bash

echo "Creating all Python files with correct code..."

# Create views.py
cat > leave_management/views.py << 'EOF'
# leave_management/views.py

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from datetime import date

from .models import LeaveRequest, Holiday, User, AuditLog, calculate_leave_days
from .forms import LeaveRequestForm, HolidayForm, EmployeeEntitlementForm


@login_required
def dashboard(request):
    if request.user.role == 'HR':
        return hr_dashboard(request)
    else:
        return employee_dashboard(request)


@login_required
def employee_dashboard(request):
    user = request.user
    requests = user.leave_requests.all()
    upcoming_leaves = user.leave_requests.filter(
        status='APPROVED',
        start_date__gte=date.today()
    ).order_by('start_date')
    
    context = {
        'user': user,
        'entitlement': user.leave_entitlement,
        'used_days': user.used_days,
        'remaining_days': user.remaining_days,
        'leave_requests': requests,
        'upcoming_leaves': upcoming_leaves,
    }
    return render(request, 'leave_management/employee_dashboard.html', context)


@login_required
def hr_dashboard(request):
    if request.user.role != 'HR':
        messages.error(request, "Access denied. HR only.")
        return redirect('dashboard')
    
    employees = User.objects.filter(role='EMPLOYEE').order_by('last_name', 'first_name')
    employee_stats = []
    for emp in employees:
        employee_stats.append({
            'employee': emp,
            'entitlement': emp.leave_entitlement,
            'used': emp.used_days,
            'remaining': emp.remaining_days,
        })
    
    pending_requests = LeaveRequest.objects.filter(status='PENDING').order_by('submitted_at')
    upcoming_leaves = LeaveRequest.objects.filter(
        status='APPROVED',
        start_date__gte=date.today()
    ).order_by('start_date')[:10]
    
    context = {
        'employee_stats': employee_stats,
        'pending_requests': pending_requests,
        'upcoming_leaves': upcoming_leaves,
    }
    return render(request, 'leave_management/hr_dashboard.html', context)


@login_required
def submit_leave_request(request):
    if request.method == 'POST':
        form = LeaveRequestForm(request.POST)
        if form.is_valid():
            leave_request = form.save(commit=False)
            leave_request.user = request.user
            leave_request.number_of_days = calculate_leave_days(
                leave_request.start_date,
                leave_request.end_date
            )
            
            if leave_request.number_of_days > request.user.remaining_days:
                messages.error(
                    request,
                    f"Insufficient leave balance. You have {request.user.remaining_days} days remaining."
                )
                return render(request, 'leave_management/submit_request.html', {'form': form})
            
            leave_request.save()
            send_leave_request_notification(leave_request)
            messages.success(request, "Leave request submitted successfully!")
            return redirect('dashboard')
    else:
        form = LeaveRequestForm()
    
    return render(request, 'leave_management/submit_request.html', {'form': form})


@login_required
def approve_leave_request(request, request_id):
    if request.user.role != 'HR':
        messages.error(request, "Access denied. HR only.")
        return redirect('dashboard')
    
    leave_request = get_object_or_404(LeaveRequest, id=request_id)
    if leave_request.status != 'PENDING':
        messages.warning(request, "This request has already been processed.")
        return redirect('dashboard')
    
    leave_request.status = 'APPROVED'
    leave_request.decision_at = timezone.now()
    leave_request.decision_by = request.user
    leave_request.save()
    
    AuditLog.objects.create(
        leave_request=leave_request,
        action='APPROVED',
        performed_by=request.user
    )
    
    send_decision_notification(leave_request)
    messages.success(request, f"Leave request for {leave_request.user.get_full_name()} approved.")
    return redirect('dashboard')


@login_required
def reject_leave_request(request, request_id):
    if request.user.role != 'HR':
        messages.error(request, "Access denied. HR only.")
        return redirect('dashboard')
    
    leave_request = get_object_or_404(LeaveRequest, id=request_id)
    if leave_request.status != 'PENDING':
        messages.warning(request, "This request has already been processed.")
        return redirect('dashboard')
    
    leave_request.status = 'REJECTED'
    leave_request.decision_at = timezone.now()
    leave_request.decision_by = request.user
    leave_request.save()
    
    AuditLog.objects.create(
        leave_request=leave_request,
        action='REJECTED',
        performed_by=request.user
    )
    
    send_decision_notification(leave_request)
    messages.success(request, f"Leave request for {leave_request.user.get_full_name()} rejected.")
    return redirect('dashboard')


@login_required
def manage_holidays(request):
    if request.user.role != 'HR':
        messages.error(request, "Access denied. HR only.")
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = HolidayForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Holiday added successfully!")
            return redirect('manage_holidays')
    else:
        form = HolidayForm()
    
    holidays = Holiday.objects.all()
    return render(request, 'leave_management/manage_holidays.html', {
        'form': form,
        'holidays': holidays
    })


@login_required
def delete_holiday(request, holiday_id):
    if request.user.role != 'HR':
        messages.error(request, "Access denied. HR only.")
        return redirect('dashboard')
    
    holiday = get_object_or_404(Holiday, id=holiday_id)
    holiday.delete()
    messages.success(request, f"Holiday '{holiday.description}' deleted.")
    return redirect('manage_holidays')


@login_required
def adjust_entitlement(request, user_id):
    if request.user.role != 'HR':
        messages.error(request, "Access denied. HR only.")
        return redirect('dashboard')
    
    employee = get_object_or_404(User, id=user_id, role='EMPLOYEE')
    
    if request.method == 'POST':
        form = EmployeeEntitlementForm(request.POST, instance=employee)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f"Leave entitlement for {employee.get_full_name()} updated to {employee.leave_entitlement} days."
            )
            return redirect('dashboard')
    else:
        form = EmployeeEntitlementForm(instance=employee)
    
    return render(request, 'leave_management/adjust_entitlement.html', {
        'form': form,
        'employee': employee
    })


def send_leave_request_notification(leave_request):
    hr_users = User.objects.filter(role='HR')
    hr_emails = [hr.email for hr in hr_users if hr.email]
    
    if not hr_emails:
        return
    
    subject = f"New Leave Request from {leave_request.user.get_full_name()}"
    message = f"""
    A new leave request has been submitted:
    
    Employee: {leave_request.user.get_full_name()}
    Start Date: {leave_request.start_date}
    End Date: {leave_request.end_date}
    Number of Days: {leave_request.number_of_days}
    Reason: {leave_request.reason or 'Not provided'}
    
    Please log in to review and approve/reject this request.
    """
    
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, hr_emails, fail_silently=True)


def send_decision_notification(leave_request):
    if not leave_request.user.email:
        return
    
    status_text = "approved" if leave_request.status == 'APPROVED' else "rejected"
    subject = f"Your Leave Request has been {status_text.capitalize()}"
    message = f"""
    Dear {leave_request.user.get_full_name()},
    
    Your leave request has been {status_text}:
    
    Start Date: {leave_request.start_date}
    End Date: {leave_request.end_date}
    Number of Days: {leave_request.number_of_days}
    Decision By: {leave_request.decision_by.get_full_name() if leave_request.decision_by else 'HR'}
    Decision Date: {leave_request.decision_at}
    
    {'Enjoy your time off!' if leave_request.status == 'APPROVED' else 'Please contact HR if you have questions.'}
    """
    
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [leave_request.user.email], fail_silently=True)
EOF

# Create forms.py
cat > leave_management/forms.py << 'EOF'
# leave_management/forms.py

from django import forms
from django.core.exceptions import ValidationError
from datetime import date
from .models import LeaveRequest, Holiday, User


class LeaveRequestForm(forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ['start_date', 'end_date', 'reason']
        widgets = {
            'start_date': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control',
                'min': date.today().isoformat()
            }),
            'end_date': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control',
                'min': date.today().isoformat()
            }),
            'reason': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Optional: Briefly explain the reason for your leave'
            }),
        }
    
    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        
        if start_date and end_date:
            if start_date < date.today():
                raise ValidationError("Start date cannot be in the past")
            
            if end_date < start_date:
                raise ValidationError("End date must be on or after start date")
            
            from .models import calculate_leave_days
            working_days = calculate_leave_days(start_date, end_date)
            
            if working_days == 0:
                raise ValidationError(
                    "Your selected dates contain no working days (only weekends/holidays). "
                    "Please select dates that include at least one working day."
                )
        
        return cleaned_data


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ['date', 'description']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'description': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., New Year\'s Day, Independence Day'
            }),
        }
    
    def clean_date(self):
        holiday_date = self.cleaned_data.get('date')
        if Holiday.objects.filter(date=holiday_date).exists():
            raise ValidationError(f"A holiday already exists for {holiday_date}")
        return holiday_date


class EmployeeEntitlementForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['leave_entitlement']
        widgets = {
            'leave_entitlement': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'max': '365'
            }),
        }
        labels = {'leave_entitlement': 'Annual Leave Entitlement (days)'}
    
    def clean_leave_entitlement(self):
        entitlement = self.cleaned_data.get('leave_entitlement')
        if entitlement < 0:
            raise ValidationError("Leave entitlement cannot be negative")
        if entitlement > 365:
            raise ValidationError("Leave entitlement cannot exceed 365 days")
        return entitlement
EOF

# Create app urls.py
cat > leave_management/urls.py << 'EOF'
# leave_management/urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('submit-request/', views.submit_leave_request, name='submit_leave_request'),
    path('approve/<int:request_id>/', views.approve_leave_request, name='approve_leave_request'),
    path('reject/<int:request_id>/', views.reject_leave_request, name='reject_leave_request'),
    path('holidays/', views.manage_holidays, name='manage_holidays'),
    path('holidays/delete/<int:holiday_id>/', views.delete_holiday, name='delete_holiday'),
    path('adjust-entitlement/<int:user_id>/', views.adjust_entitlement, name='adjust_entitlement'),
]
EOF

echo "✅ All Python files created successfully!"
echo "Now run: python manage.py makemigrations"
