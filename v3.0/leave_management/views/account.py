"""The pages behind the avatar menu: Mon profil, Changer mon mot de passe."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator

from ..forms import ProfileForm
from ..services.navigation import role_label
from .common import security_logger


@login_required
def profile(request):
    """
    What a person may change about their own account.

    Role and entitlement are shown but not editable: they belong to HR
    and to a superuser, and ProfileForm does not carry them, so a crafted
    POST cannot set them either.
    """
    if request.method == 'POST':
        before = {
            'email': request.user.email,
            'department': request.user.department,
            'notification_preference': request.user.notification_preference,
        }
        form = ProfileForm(request.POST, instance=request.user)

        if form.is_valid():
            form.save()

            changes = [
                f'{field}: {before[field]} -> {getattr(request.user, field)}'
                for field in before
                if before[field] != getattr(request.user, field)
            ]
            if changes:
                security_logger.info(
                    'PROFILE_UPDATED user=%s %s',
                    request.user.username,
                    '; '.join(str(change) for change in changes),
                )

            messages.success(request, 'Votre profil a été mis à jour.')
            return redirect('profile')
    else:
        form = ProfileForm(instance=request.user)

    return render(
        request,
        'leave_management/profile.html',
        {
            'form': form,
            'role_label': role_label(request.user),
        },
    )


@method_decorator(login_required, name='dispatch')
class ChangePasswordView(PasswordChangeView):
    """
    Django's own view, with the new design and a security log line.

    Django handles the old-password check and runs
    AUTH_PASSWORD_VALIDATORS, so the rules are the same ones that apply
    when HR creates an account.
    """

    template_name = 'leave_management/password_change.html'
    success_url = reverse_lazy('profile')

    def form_valid(self, response):
        result = super().form_valid(response)
        security_logger.warning(
            'PASSWORD_CHANGED user=%s', self.request.user.username
        )
        messages.success(self.request, 'Votre mot de passe a été modifié.')
        return result

    def form_invalid(self, form):
        security_logger.info(
            'PASSWORD_CHANGE_REFUSED user=%s', self.request.user.username
        )
        return super().form_invalid(form)
