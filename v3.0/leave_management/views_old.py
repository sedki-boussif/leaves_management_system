# leave_management/views.py

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.mail import send_mail, EmailMessage
from django.conf import settings
from django.utils import timezone
from django.db.models import Sum, Count, Q
from django.http import HttpResponse, FileResponse
from datetime import date, datetime, timedelta

from .models import LeaveRequest, Holiday, User, AuditLog, calculate_leave_days
from .forms import LeaveRequestForm, HolidayForm, EmployeeEntitlementForm, UserRegistrationForm
from .pdf_reports import AnnualReportPDF, generate_employee_report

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
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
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
                    f"Solde de congés insuffisant. Il vous reste {request.user.remaining_days} jours."
                )
                return render(request, 'leave_management/submit_request.html', {'form': form})
            
            leave_request.save()
            send_leave_request_notification(leave_request)
            messages.success(request, "Demande de congé soumise avec succès !")
            return redirect('dashboard')
    else:
        form = LeaveRequestForm()
    
    return render(request, 'leave_management/submit_request.html', {'form': form})


@login_required
def cancel_leave_request(request, request_id):
    """Allow employee to cancel their own pending request"""
    leave_request = get_object_or_404(LeaveRequest, id=request_id, user=request.user)
    if leave_request.status != 'PENDING':
        messages.warning(request, "Seules les demandes en attente peuvent être annulées.")
        return redirect('dashboard')
    
    leave_request.status = 'CANCELLED'
    leave_request.decision_at = timezone.now()
    leave_request.decision_by = None
    leave_request.save()
    
    AuditLog.objects.create(
        leave_request=leave_request,
        action='CANCELLED',
        performed_by=request.user
    )
    messages.success(request, "Demande de congé annulée.")
    return redirect('dashboard')


@login_required
def approve_leave_request(request, request_id):
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    leave_request = get_object_or_404(LeaveRequest, id=request_id)
    if leave_request.status != 'PENDING':
        messages.warning(request, "Cette demande a déjà été traitée.")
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
    messages.success(request, f"Demande de congé pour {leave_request.user.get_full_name()} approuvée.")
    return redirect('dashboard')


@login_required
def reject_leave_request(request, request_id):
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    leave_request = get_object_or_404(LeaveRequest, id=request_id)
    if leave_request.status != 'PENDING':
        messages.warning(request, "Cette demande a déjà été traitée.")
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
    messages.success(request, f"Demande de congé pour {leave_request.user.get_full_name()} rejetée.")
    return redirect('dashboard')


@login_required
def manage_holidays(request):
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = HolidayForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Jour férié ajouté avec succès !")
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
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    holiday = get_object_or_404(Holiday, id=holiday_id)
    holiday.delete()
    messages.success(request, f"Jour férié '{holiday.description}' supprimé.")
    return redirect('manage_holidays')


@login_required
def cancel_leave_request(request, request_id):
    """Allow employees to cancel their own pending leave requests"""
    leave_request = get_object_or_404(LeaveRequest, id=request_id)
    
    # Only the request owner can cancel it
    if leave_request.user != request.user:
        messages.error(request, "Accès refusé. Vous ne pouvez annuler que vos propres demandes.")
        return redirect('dashboard')
    
    # Only pending requests can be cancelled
    if leave_request.status != 'PENDING':
        messages.warning(request, "Seules les demandes en attente peuvent être annulées.")
        return redirect('dashboard')
    
    leave_request.status = 'CANCELLED'
    leave_request.decision_at = timezone.now()
    leave_request.decision_by = request.user
    leave_request.save()
    
    AuditLog.objects.create(
        leave_request=leave_request,
        action='CANCELLED',
        performed_by=request.user
    )
    
    messages.success(request, "Votre demande de congé a été annulée.")
    return redirect('dashboard')


@login_required
def adjust_entitlement(request, user_id):
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    employee = get_object_or_404(User, id=user_id, role='EMPLOYEE')
    
    if request.method == 'POST':
        form = EmployeeEntitlementForm(request.POST, instance=employee)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f"Droit aux congés pour {employee.get_full_name()} mis à jour à {employee.leave_entitlement} jours."
            )
            return redirect('dashboard')
    else:
        form = EmployeeEntitlementForm(instance=employee)
    
    return render(request, 'leave_management/adjust_entitlement.html', {
        'form': form,
        'employee': employee
    })
@login_required
def generate_annual_report(request):
    """Générer le rapport annuel complet (RH seulement)"""
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. RH uniquement.")
        return redirect('dashboard')
    
    year = request.GET.get('year', datetime.now().year)
    try:
        year = int(year)
    except ValueError:
        year = datetime.now().year
    
    # Générer le PDF
    pdf_generator = AnnualReportPDF(year=year)
    pdf_buffer = pdf_generator.generate_report(report_type='complete')
    
    # Retourner le PDF
    response = HttpResponse(pdf_buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="rapport_annuel_{year}.pdf"'
    
    return response


@login_required
def generate_employee_report_pdf(request, user_id):
    """Générer le rapport individuel d'un employé (RH seulement)"""
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. RH uniquement.")
        return redirect('dashboard')
    
    employee = get_object_or_404(User, id=user_id, role='EMPLOYEE')
    year = request.GET.get('year', datetime.now().year)
    
    try:
        year = int(year)
    except ValueError:
        year = datetime.now().year
    
    # Générer le PDF
    pdf_buffer = generate_employee_report(employee, year=year)
    
    # Retourner le PDF
    response = HttpResponse(pdf_buffer, content_type='application/pdf')
    filename = f"rapport_{employee.username}_{year}.pdf"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    return response


@login_required
def reports_page(request):
    """Page de gestion des rapports (RH seulement)"""
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. RH uniquement.")
        return redirect('dashboard')
    
    # Années disponibles: de 2025 jusqu'à l'année en cours
    current_year = datetime.now().year
    start_year = 2025
    
    # Si on est avant 2025, utiliser l'année actuelle comme début
    if current_year < start_year:
        years = [current_year]
    else:
        years = range(current_year, start_year - 1, -1)
    
    # Liste des employés
    employees = User.objects.filter(role='EMPLOYEE').order_by('last_name', 'first_name')
    
    context = {
        'years': years,
        'employees': employees,
        'current_year': current_year,
        'start_year': start_year,
    }
    
    return render(request, 'leave_management/reports.html', context)
def send_leave_request_notification(leave_request):
    hr_users = User.objects.filter(role='HR')
    hr_emails = [hr.email for hr in hr_users if hr.email]
    
    if not hr_emails:
        return
    
    subject = f"Nouvelle demande de congé de {leave_request.user.get_full_name()}"
    message = f"""
    Une nouvelle demande de congé a été soumise :
    
    Employé : {leave_request.user.get_full_name()}
    Date de début : {leave_request.start_date}
    Date de fin : {leave_request.end_date}
    Nombre de jours : {leave_request.number_of_days}
    Raison : {leave_request.reason or 'Non fournie'}
    
    Veuillez vous connecter pour examiner et approuver/rejeter cette demande.
    """
    
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, hr_emails, fail_silently=True)


def send_decision_notification(leave_request):
    if not leave_request.user.email:
        return
    
    status_text = "approuvée" if leave_request.status == 'APPROVED' else "rejetée"
    subject = f"Votre demande de congé a été {status_text}"
    message = f"""
    Cher/Chère {leave_request.user.get_full_name()},
    
    Votre demande de congé a été {status_text} :
    
    Date de début : {leave_request.start_date}
    Date de fin : {leave_request.end_date}
    Nombre de jours : {leave_request.number_of_days}
    Décision par : {leave_request.decision_by.get_full_name() if leave_request.decision_by else 'RH'}
    Date de décision : {leave_request.decision_at}
    
    {'Profitez bien de votre congé !' if leave_request.status == 'APPROVED' else 'Veuillez contacter les RH si vous avez des questions.'}
    """
    
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [leave_request.user.email], fail_silently=True)


@login_required
def manage_users(request):
    """HR view to manage users - add, view, edit users"""
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    users = User.objects.all().order_by('last_name', 'first_name')
    return render(request, 'leave_management/manage_users.html', {'users': users})


@login_required
def add_user(request):
    """HR view to add new users"""
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, f"Utilisateur {user.get_full_name()} créé avec succès !")
            return redirect('manage_users')
    else:
        form = UserRegistrationForm()
    
    return render(request, 'leave_management/add_user.html', {'form': form})


@login_required
def edit_user(request, user_id):
    """HR view to edit user details"""
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    user = get_object_or_404(User, id=user_id)
    
    if request.method == 'POST':
        form = EmployeeEntitlementForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, f"Utilisateur {user.get_full_name()} mis à jour avec succès !")
            return redirect('manage_users')
    else:
        form = EmployeeEntitlementForm(instance=user)
    
    return render(request, 'leave_management/edit_user.html', {
        'form': form,
        'user': user
    })


@login_required
def delete_user(request, user_id):
    """HR view to delete users"""
    if request.user.role != 'HR':
        messages.error(request, "Accès refusé. Réservé aux RH uniquement.")
        return redirect('dashboard')
    
    user = get_object_or_404(User, id=user_id)
    
    # Prevent deletion of the current user
    if user == request.user:
        messages.error(request, "Vous ne pouvez pas supprimer votre propre compte.")
        return redirect('manage_users')
    
    if request.method == 'POST':
        user_name = user.get_full_name()
        user.delete()
        messages.success(request, f"Utilisateur {user_name} supprimé avec succès.")
        return redirect('manage_users')
    
    return render(request, 'leave_management/delete_user.html', {'user': user})
