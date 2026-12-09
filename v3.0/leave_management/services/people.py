"""
Who counts as an employee.

One question, asked in a dozen places: the dashboards, the badge counts,
the reports, the planning and the annual reset all need "the employees".
Before this module each of them wrote
`User.objects.filter(role=Role.EMPLOYEE)`, which quietly includes the
administrator: `createsuperuser` leaves the new account with the default
role EMPLOYEE, so the superuser appeared in every employee list, was
counted in every statistic, and showed up in the team planning with an
empty balance.

A superuser is an administrator, not a member of staff taking leave, so
`employees()` excludes them. It is a query filter and nothing else — no
account is changed, and an administrator who genuinely is also an
employee should have a normal account for that.
"""

from ..models import Role, User


def employees():
    """
    Every account that is a member of staff, unordered.

    Callers add their own ordering; `employees_by_name()` is the common
    one.
    """
    return User.objects.filter(role=Role.EMPLOYEE, is_superuser=False)


def employees_by_name():
    """The employees, in the order every list page shows them."""
    return employees().order_by('last_name', 'first_name')
