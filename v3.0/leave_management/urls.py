# leave_management/urls.py

from django.urls import path

from . import views

urlpatterns = [
    # Dashboard Routes
    path('', views.dashboard, name='dashboard'),
    path('employee/', views.employee_dashboard, name='employee_dashboard'),
    path('hr/', views.hr_dashboard, name='hr_dashboard'),
    path('ceo/', views.ceo_dashboard, name='ceo_dashboard'),
    # Leave Request Routes
    path(
        'submit-request/',
        views.submit_leave_request,
        name='submit_leave_request',
    ),
    # Nouvelle demande (4b): the calendar fragment and the
    # confirmation screen the submit redirects to.
    path(
        'submit-request/calendrier/',
        views.request_picker,
        name='request_picker',
    ),
    path(
        'demande/<int:request_id>/envoyee/',
        views.request_submitted,
        name='request_submitted',
    ),
    # Mes demandes (4b): its own screen, and the list alone for HTMX.
    path('mes-demandes/', views.my_requests, name='my_requests'),
    path(
        'mes-demandes/liste/',
        views.my_requests_list,
        name='my_requests_list',
    ),
    path(
        'cancel/<int:request_id>/',
        views.cancel_leave_request,
        name='cancel_leave_request',
    ),
    # HR Review Routes (NEW)
    path(
        'hr/review/<int:request_id>/',
        views.hr_review_request,
        name='hr_review_request',
    ),
    # CEO Decision Routes (NEW)
    path(
        'ceo/review/<int:request_id>/',
        views.ceo_review_request,
        name='ceo_review_request',
    ),
    # Planning d'équipe (4b): one page for every role; what each sees
    # is decided by services/planning.py, not by the template.
    path('planning/', views.team_planning, name='team_planning'),
    # Holiday Management
    path('holidays/', views.manage_holidays, name='manage_holidays'),
    path(
        'holidays/delete/<int:holiday_id>/',
        views.delete_holiday,
        name='delete_holiday',
    ),
    # User Management
    path(
        'adjust-entitlement/<int:user_id>/',
        views.adjust_entitlement,
        name='adjust_entitlement',
    ),
    path(
        'adjust-balance/<int:user_id>/',
        views.adjust_balance,
        name='adjust_balance',
    ),
    path('users/', views.manage_users, name='manage_users'),
    path('users/add/', views.add_user, name='add_user'),
    path('users/edit/<int:user_id>/', views.edit_user, name='edit_user'),
    path('users/delete/<int:user_id>/', views.delete_user, name='delete_user'),
    # Mon compte
    path('profil/', views.profile, name='profile'),
    path(
        'profil/mot-de-passe/',
        views.ChangePasswordView.as_view(),
        name='password_change',
    ),
    # Components gallery: a development aid, superuser + DEBUG only.
    path('composants/', views.components_gallery, name='components_gallery'),
    # Reports
    path('reports/', views.reports_page, name='reports_page'),
    path(
        'reports/annual/',
        views.generate_annual_report,
        name='generate_annual_report',
    ),
]
