from django.apps import AppConfig


class LeaveManagementConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'leave_management'

    def ready(self):
        # Importing the module connects the authentication receivers; the
        # axes ones are connected explicitly because they import axes,
        # which must happen after the app registry is populated.
        from . import signals

        signals.connect_axes_signals()
