# leave_management/admin.py

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, LeaveRequest, Holiday, AuditLog, LeaveAdjustment


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ['username', 'email', 'first_name', 'last_name', 'role', 'leave_entitlement']
    list_filter = ['role', 'is_staff', 'is_active']
    search_fields = ['username', 'email', 'first_name', 'last_name']
    
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Gestion des congés', {
            'fields': ('role', 'leave_entitlement')
        }),
    )
    
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Gestion des congés', {
            'fields': ('role', 'leave_entitlement')
        }),
    )


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ['user', 'start_date', 'end_date', 'number_of_days', 'status', 'submitted_at']
    list_filter = ['status', 'submitted_at', 'start_date']
    search_fields = ['user__username', 'user__first_name', 'user__last_name']
    readonly_fields = ['submitted_at', 'decision_at']
    
    fieldsets = (
        ('Détails de la demande', {
            'fields': ('user', 'start_date', 'end_date', 'number_of_days', 'reason')
        }),
        ('Statut', {
            'fields': ('status', 'submitted_at', 'decision_at', 'decision_by')
        }),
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
    readonly_fields = ['leave_request', 'action', 'performed_by', 'performed_at', 'notes']
    
    def has_add_permission(self, request):
        return False
    
    def has_change_permission(self, request, obj=None):
        return False


@admin.register(LeaveAdjustment)
class LeaveAdjustmentAdmin(admin.ModelAdmin):
    list_display = ['user', 'year', 'days', 'created_by', 'created_at']
    list_filter = ['year', 'created_at']
    search_fields = ['user__username', 'user__first_name', 'user__last_name', 'reason']
    readonly_fields = ['created_at']
