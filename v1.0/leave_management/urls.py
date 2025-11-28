# leave_management/urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('submit-request/', views.submit_leave_request, name='submit_leave_request'),
    path('approve/<int:request_id>/', views.approve_leave_request, name='approve_leave_request'),
    path('reject/<int:request_id>/', views.reject_leave_request, name='reject_leave_request'),
    path('cancel/<int:request_id>/', views.cancel_leave_request, name='cancel_leave_request'),
    path('holidays/', views.manage_holidays, name='manage_holidays'),
    path('holidays/delete/<int:holiday_id>/', views.delete_holiday, name='delete_holiday'),
    path('adjust-entitlement/<int:user_id>/', views.adjust_entitlement, name='adjust_entitlement'),
    path('users/', views.manage_users, name='manage_users'),
    path('users/add/', views.add_user, name='add_user'),
    path('users/edit/<int:user_id>/', views.edit_user, name='edit_user'),
    path('users/delete/<int:user_id>/', views.delete_user, name='delete_user'),
    path('reports/', views.reports_page, name='reports_page'),
    path('reports/annual/', views.generate_annual_report, name='generate_annual_report'),
    path('reports/employee/<int:user_id>/', views.generate_employee_report_pdf, name='generate_employee_report'),
    
]
