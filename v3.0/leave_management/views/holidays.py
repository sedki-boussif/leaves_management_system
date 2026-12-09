"""Public holidays, which are excluded from every leave calculation."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import HolidayForm
from ..models import Holiday, Role
from .common import role_required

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
