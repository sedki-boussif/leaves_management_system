"""
The views, split by subject.

    account.py     Mon profil and Changer mon mot de passe
    account.py     Mon profil and Changer mon mot de passe
    common.py      the role_required decorator and the review-screen
                   context shared by the two review templates
    gallery.py     the components gallery (superuser, DEBUG only)
    gallery.py     the components gallery (superuser, DEBUG only)
    dashboards.py  routing plus the employee, RH and CEO dashboards
    requests.py    the employee's own list, submitting, cancelling
    reviews.py     the RH review and the CEO decision
    users.py       accounts, entitlements, balance corrections
    holidays.py    public holidays
    planning.py    the team planning, shared by every role
    reports.py     the reports hub and the annual PDF

Every view is re-exported here, so `from . import views` followed by
`views.hr_dashboard` keeps working and urls.py did not change — the URL
paths and names are exactly what they were.

The views themselves only validate input, call a service and render.
The business logic lives in leave_management/services/.
"""

from .account import ChangePasswordView, profile
from .common import (
    ROLE_REFUSAL_MESSAGES,
    logger,
    review_context,
    role_required,
    security_logger,
)
from .dashboards import (
    ceo_dashboard,
    dashboard,
    employee_dashboard,
    hr_dashboard,
)
from .gallery import components_gallery
from .holidays import delete_holiday, manage_holidays
from .planning import team_planning
from .reports import (
    REPORT_MAX_YEAR_OFFSET,
    REPORT_MIN_YEAR,
    generate_annual_report,
    reports_page,
)
from .requests import (
    cancel_leave_request,
    my_requests,
    my_requests_list,
    request_picker,
    request_submitted,
    submit_leave_request,
)
from .reviews import ceo_review_request, hr_review_request
from .users import (
    add_user,
    adjust_balance,
    adjust_entitlement,
    delete_user,
    edit_user,
    manage_users,
)

#: Everything urls.py resolves, plus the helpers the tests reach for.
__all__ = [
    'add_user',
    'adjust_balance',
    'adjust_entitlement',
    'cancel_leave_request',
    'ceo_dashboard',
    'ceo_review_request',
    'dashboard',
    'delete_holiday',
    'delete_user',
    'edit_user',
    'employee_dashboard',
    'generate_annual_report',
    'hr_dashboard',
    'hr_review_request',
    'manage_holidays',
    'manage_users',
    'my_requests',
    'my_requests_list',
    'reports_page',
    'request_picker',
    'request_submitted',
    'review_context',
    'role_required',
    'submit_leave_request',
    'team_planning',
]
