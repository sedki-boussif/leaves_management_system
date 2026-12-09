# leave_management/admin.py

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db.models import Count

from .models import (
    AuditLog,
    Department,
    EmailOutbox,
    Holiday,
    LeaveAdjustment,
    LeaveRequest,
    User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = [
        'username',
        'email',
        'first_name',
        'last_name',
        'role',
        'department',
        'leave_entitlement',
    ]
    list_filter = ['role', 'department', 'is_staff', 'is_active']
    search_fields = ['username', 'email', 'first_name', 'last_name']

    fieldsets = (
        *BaseUserAdmin.fieldsets,
        (
            'Gestion des congés',
            {
                'fields': (
                    'role',
                    'department',
                    'leave_entitlement',
                    'notification_preference',
                )
            },
        ),
    )

    add_fieldsets = (
        *BaseUserAdmin.add_fieldsets,
        (
            'Gestion des congés',
            {'fields': ('role', 'department', 'leave_entitlement')},
        ),
    )


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    """Services, also managed by HR from « Employés et soldes »."""

    list_display = ['name', 'member_count']
    search_fields = ['name']
    ordering = ['name']

    def get_queryset(self, request):
        return (
            super().get_queryset(request).annotate(_members=Count('members'))
        )

    @admin.display(description="Employés", ordering='_members')
    def member_count(self, obj):
        return obj._members


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = [
        'user',
        'start_date',
        'end_date',
        'number_of_days',
        'status',
        'submitted_at',
    ]
    list_filter = ['status', 'submitted_at', 'start_date']
    search_fields = ['user__username', 'user__first_name', 'user__last_name']
    readonly_fields = ['submitted_at', 'decision_at']

    fieldsets = (
        (
            'Détails de la demande',
            {
                'fields': (
                    'user',
                    'start_date',
                    'end_date',
                    'number_of_days',
                    'reason',
                )
            },
        ),
        (
            'Statut',
            {
                'fields': (
                    'status',
                    'submitted_at',
                    'decision_at',
                    'decision_by',
                )
            },
        ),
    )


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ['date', 'description']
    ordering = ['date']
    search_fields = ['description']


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ['leave_request', 'action', 'performed_by', 'performed_at']
    list_filter = ['action', 'performed_at']
    readonly_fields = [
        'leave_request',
        'action',
        'performed_by',
        'performed_at',
        'notes',
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(LeaveAdjustment)
class LeaveAdjustmentAdmin(admin.ModelAdmin):
    list_display = ['user', 'year', 'days', 'created_by', 'created_at']
    list_filter = ['year', 'created_at']
    search_fields = [
        'user__username',
        'user__first_name',
        'user__last_name',
        'reason',
    ]
    readonly_fields = ['created_at']


@admin.register(EmailOutbox)
class EmailOutboxAdmin(admin.ModelAdmin):
    """
    Read-only view of the notification queue.

    This is where to look when somebody says they never got an e-mail:
    the row shows how many attempts were made and the exact SMTP error.
    Nothing is editable — a message is queued by the application and
    sent by `manage.py send_queued_emails`, and hand-editing a row would
    only confuse the two.
    """

    list_display = [
        'created_at',
        'status',
        'label',
        'subject',
        'to',
        'attempts',
        'sent_at',
    ]
    list_filter = ['status', 'label', 'created_at']
    search_fields = ['subject', 'to', 'body', 'last_error']
    date_hierarchy = 'created_at'
    readonly_fields = [
        'to',
        'subject',
        'body',
        'label',
        'status',
        'attempts',
        'last_error',
        'created_at',
        'next_attempt_at',
        'sent_at',
    ]

    fieldsets = (
        ('Message', {'fields': ('label', 'to', 'subject', 'body')}),
        (
            'État',
            {
                'fields': (
                    'status',
                    'attempts',
                    'last_error',
                    'created_at',
                    'next_attempt_at',
                    'sent_at',
                ),
            },
        ),
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
