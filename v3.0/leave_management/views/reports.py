"""The reports hub and the annual PDF."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from ..models import PENDING_STATUSES, LeaveRequest, LeaveStatus, Role
from ..pdf_reports import AnnualReportPDF
from ..services import people
from .common import logger, role_required


@login_required
@role_required(Role.HR, Role.CEO)
def reports_page(request):
    """Reports hub"""
    current_year = timezone.localdate().year
    start_year = 2025
    end_year = current_year + 5
    years = list(range(end_year, start_year - 1, -1))

    employees = people.employees_by_name()

    # Every figure on this page is about the staff, so the
    # administrator's own account and requests are left out of all of
    # them — see services.people.
    staff_requests = LeaveRequest.objects.filter(user__is_superuser=False)

    total_requests = staff_requests.filter(
        start_date__year=current_year
    ).count()
    approved_requests = staff_requests.filter(
        start_date__year=current_year, status=LeaveStatus.APPROVED
    ).count()
    pending_requests = staff_requests.filter(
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
            f"quatre chiffres, par exemple {timezone.localdate().year}.",
        )
        return redirect('reports_page')

    max_year = timezone.localdate().year + REPORT_MAX_YEAR_OFFSET
    if not REPORT_MIN_YEAR <= year <= max_year:
        messages.error(
            request,
            f"Année hors limites : {year}. Choisissez une année entre "
            f"{REPORT_MIN_YEAR} et {max_year}.",
        )
        return redirect('reports_page')

    try:
        pdf_generator = AnnualReportPDF(year=year)
        pdf_buffer = pdf_generator.generate_report(report_type='complete')
    except Exception:
        # A report that cannot be built must not look like a broken site.
        logger.exception(
            "Échec de génération du rapport annuel %s demandé par %s",
            year,
            request.user.username,
        )
        messages.error(
            request,
            f"Le rapport {year} n'a pas pu être généré. "
            "L'incident a été enregistré ; contactez l'administrateur si "
            "le problème persiste.",
        )
        return redirect('reports_page')

    response = HttpResponse(
        pdf_buffer.getvalue(), content_type='application/pdf'
    )
    # 'inline' tells the browser to display the PDF instead of downloading it.
    # The user can then print or save it from the browser's native PDF viewer.
    response['Content-Disposition'] = (
        f'inline; filename="rapport_annuel_{year}.pdf"'
    )

    return response
