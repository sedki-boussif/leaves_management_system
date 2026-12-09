from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

urlpatterns = [
    # The admin path comes from the ADMIN_URL setting; its default is the
    # historical 'etoile-formation-conge/admin/' so existing links keep
    # working. Every other URL under /etoile-formation-conge/ is unchanged.
    path(settings.ADMIN_URL, admin.site.urls),
    path('etoile-formation-conge/', include('leave_management.urls')),
    path(
        'etoile-formation-conge/login/',
        auth_views.LoginView.as_view(template_name='registration/login.html'),
        name='login',
    ),
    path(
        'etoile-formation-conge/logout/',
        auth_views.LogoutView.as_view(),
        name='logout',
    ),
]
