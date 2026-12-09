"""Template filter for showing a cool-off duration in French."""

from datetime import timedelta

from django import template

register = template.Library()


@register.filter
def en_minutes(value):
    """
    Turn a timedelta into a whole number of minutes.

    django-axes hands the lockout template a `cooloff_timedelta`; rendering
    it directly would show "0:30:00" to the employee.
    """
    if not isinstance(value, timedelta):
        return value
    return int(round(value.total_seconds() / 60))
