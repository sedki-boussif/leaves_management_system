"""
The views, split by subject.

    common.py      the role_required decorator and the review-screen
                   context shared by the two review templates
    dashboards.py  routing plus the employee, RH and CEO dashboards
    requests.py    submitting and cancelling
    reviews.py     the RH review and the CEO decision
    users.py       accounts, entitlements, balance corrections
    holidays.py    public holidays
    reports.py     the reports hub and the annual PDF

Every view is re-exported here, so `from . import views` followed by
`views.hr_dashboard` keeps working and urls.py did not change — the URL
paths and names are exactly what they were.

The views themselves only validate input, call a service and render.
The business logic lives in leave_management/services/.
"""

from .common import (  # noqa: F401
    ROLE_REFUSAL_MESSAGES, logger, review_context, role_required,
    security_logger,
)
from .dashboards import (  # noqa: F401
    ceo_dashboard, dashboard, employee_dashboard, hr_dashboard,
)
from .holidays import delete_holiday, manage_holidays  # noqa: F401
from .reports import (  # noqa: F401
    REPORT_MAX_YEAR_OFFSET, REPORT_MIN_YEAR, generate_annual_report,
    reports_page,
)
from .requests import cancel_leave_request, submit_leave_request  # noqa: F401
from .reviews import ceo_review_request, hr_review_request  # noqa: F401
from .users import (  # noqa: F401
    add_user, adjust_balance, adjust_entitlement, delete_user, edit_user,
    manage_users,
)

#: Everything urls.py resolves, plus the helpers the tests reach for.
__all__ = [
    'dashboard',
    'employee_dashboard',
    'hr_dashboard',
    'ceo_dashboard',
    'submit_leave_request',
    'cancel_leave_request',
    'hr_review_request',
    'ceo_review_request',
    'manage_holidays',
    'delete_holiday',
    'manage_users',
    'add_user',
    'edit_user',
    'delete_user',
    'adjust_entitlement',
    'adjust_balance',
    'reports_page',
    'generate_annual_report',
    'role_required',
    'review_context',
]
