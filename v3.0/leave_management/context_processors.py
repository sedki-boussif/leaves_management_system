"""
Context the app shell needs on every page.

One processor, so a view never has to remember to pass the navigation and
no template has to work out who sees what. Everything here is cheap: the
menu costs three queries for HR, the DG and a superuser and none for an
employee, and nothing at all for an anonymous visitor.
"""

from django.conf import settings

from .services import navigation


def shell(request):
    """The sidebar, the bottom bar and the user card."""
    user = getattr(request, 'user', None)

    menu = navigation.menu_for(user)

    return {
        'nav_menu': menu,
        'nav_user_items': navigation.user_menu_items(),
        'nav_role_label': navigation.role_label(user),
        # The components gallery is a development aid, not a feature.
        'show_gallery_link': bool(
            settings.DEBUG
            and user is not None
            and getattr(user, 'is_superuser', False)
        ),
    }
