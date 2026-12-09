"""
The shared components, as inclusion tags.

Each tag builds a small context and renders one template from
templates/components/. Keeping them as tags rather than bare `{% include %}`
means the call sites cannot forget an argument, and the defaults live in one
place.

    {% status_badge request.status %}
    {{ request.status|status_label }}
    {% stat_card "À traiter" 4 url="hr_dashboard" note="1 depuis plus de 48 h" %}
    {% request_card leave show_employee=True %}
    {% status_timeline leave %}
    {% balance_bar entitlement=30 used=12 pending=2 %}
    {% balance_card balance %}
    {% empty_state "Tout est traité." icon="check2-circle" %}
    {% page_header "Jours fériés" subtitle="…" %}
"""

from django import template

from ..models import LeaveStatus, status_presentation

register = template.Library()


@register.inclusion_tag('components/status_badge.html')
def status_badge(status, size=''):
    """
    The one way a status is ever shown.

    `size` may be 'sm' for a tighter badge inside a dense table row.
    """
    presentation = status_presentation(status)
    return {
        'label': presentation['label'],
        'tone': presentation['tone'],
        'icon': presentation['icon'],
        'size': size,
    }


@register.filter
def status_label(status):
    """
    The short label alone, for a context that cannot render a badge.

    The plain-text notification e-mails use this: an employee reading
    "Chez le DG" in their inbox and "Chez le DG" on the page is being
    told the same thing, which `get_status_display()` — "Approuvé RH - En
    attente CEO" — was not. The enum labels stay as they are, because
    they are the stored field's choices and the Django admin's wording;
    see models.STATUS_PRESENTATION.
    """
    return status_presentation(status)['label']


@register.inclusion_tag('components/stat_card.html')
def stat_card(label, value, url=None, note='', note_tone='', value_tone=''):
    """
    Label, big number, one line under it. The whole card is a link when a
    url is given, a plain box when it is not.

    `note_tone` / `value_tone` may be 'alert' to turn the text red, which
    the brief uses for overdue work and negative balances.
    """
    return {
        'label': label,
        'value': value,
        'url': url,
        'note': note,
        'note_tone': note_tone,
        'value_tone': value_tone,
    }


@register.inclusion_tag('components/request_card.html')
def request_card(
    leave_request,
    show_employee=False,
    show_timeline=True,
    actions=None,
    cancel=False,
    cancel_next='',
):
    """
    One leave request as a card: who, when, how many working days, status,
    and the RH/DG comment when there is one.

    `show_employee` adds the avatar, name and service — on for the RH and
    DG queues, off on an employee's own list where the name is redundant.

    `cancel=True` offers "Annuler" on a request that can still be
    cancelled, through the shared confirm dialog. Whether it *can* be is
    the model's answer, not the caller's, so a card can always be asked
    for it. `cancel_next` is where to return afterwards.
    """
    return {
        'leave': leave_request,
        'show_employee': show_employee,
        'show_timeline': show_timeline,
        'actions': actions,
        'cancel': cancel and leave_request.can_be_cancelled(),
        'cancel_next': cancel_next,
    }


@register.inclusion_tag('components/status_timeline.html')
def status_timeline(leave_request):
    """
    Soumis → RH → DG.

    Each step is 'done', 'current', 'failed' or 'future', worked out here
    rather than with a chain of {% if %} in the template.
    """
    status = leave_request.status

    submitted = 'done'
    hr_step = 'future'
    ceo_step = 'future'

    if status == LeaveStatus.PENDING:
        hr_step = 'current'
    elif status == LeaveStatus.HR_APPROVED:
        hr_step = 'done'
        ceo_step = 'current'
    elif status == LeaveStatus.APPROVED:
        hr_step = 'done'
        ceo_step = 'done'
    elif status == LeaveStatus.REJECTED_BY_HR:
        hr_step = 'failed'
    elif status == LeaveStatus.REJECTED_BY_CEO:
        hr_step = 'done'
        ceo_step = 'failed'
    elif status == LeaveStatus.CANCELLED:
        # Cancelled: nothing after submission happened.
        submitted = 'done'

    return {
        'cancelled': status == LeaveStatus.CANCELLED,
        'steps': [
            {'label': 'Soumis', 'state': submitted},
            {'label': 'RH', 'state': hr_step},
            {'label': 'DG', 'state': ceo_step},
        ],
    }


@register.inclusion_tag('components/balance_bar.html')
def balance_bar(
    entitlement=0, used=0, pending=0, request_days=0, show_legend=True
):
    """
    One bar: used / pending / this request / available.

    Widths are percentages of the entitlement, computed here because a
    template cannot divide. The total is clamped so an over-booked balance
    fills the bar instead of overflowing it.
    """
    try:
        total = max(int(entitlement or 0), 0)
        used = max(int(used or 0), 0)
        pending = max(int(pending or 0), 0)
        request_days = max(int(request_days or 0), 0)
    except (TypeError, ValueError):
        total = used = pending = request_days = 0

    available = total - used - pending - request_days

    def percent(part):
        if total <= 0:
            return 0
        return min(round(part / total * 100), 100)

    used_pc = percent(used)
    pending_pc = min(percent(pending), 100 - used_pc)
    request_pc = min(percent(request_days), 100 - used_pc - pending_pc)

    return {
        'entitlement': total,
        'used': used,
        'used_pc': used_pc,
        'pending': pending,
        'pending_pc': pending_pc,
        'request_days': request_days,
        'request_pc': request_pc,
        'available': available,
        'negative': available < 0,
        'show_legend': show_legend,
    }


@register.inclusion_tag('components/balance_card.html')
def balance_card(balance, label=''):
    """
    The blue card at the top of the employee's home page.

    `balance` is a services.balance.balance_summary() dict, so the figure
    shown is the one the submission check uses — including the RH's
    adjustments, which is the whole reason this reads `available` rather
    than entitlement minus used.

    The bar is used + pending as a share of the entitlement; the widths
    are percentages computed here, because a template cannot divide and
    an inline style is banned (brief). A balance already overspent gets
    a full bar and says so, rather than a segment wider than its box.
    """
    entitlement = max(int(balance.get('entitlement') or 0), 0)
    used = max(int(balance.get('used') or 0), 0)
    pending = max(int(balance.get('pending') or 0), 0)
    available = balance.get('available') or 0

    def percent(part):
        if entitlement <= 0:
            return 0
        return min(round(part / entitlement * 100), 100)

    used_pc = percent(used)
    pending_pc = min(percent(pending), 100 - used_pc)

    return {
        'label': label or f"Solde {balance.get('year', '')}".strip(),
        'available': available,
        'negative': available < 0,
        'used': used,
        'used_pc': used_pc,
        'pending': pending,
        'pending_pc': pending_pc,
        'entitlement': entitlement,
    }


@register.inclusion_tag('components/empty_state.html')
def empty_state(text, icon='inbox', action_url=None, action_label=''):
    """One sentence and, when there is one, the next useful action."""
    return {
        'text': text,
        'icon': icon,
        'action_url': action_url,
        'action_label': action_label,
    }


@register.inclusion_tag('components/page_header.html', takes_context=True)
def page_header(context, title, subtitle=''):
    """
    Title, one-line subtitle, and whatever the page put in `header_actions`.

    Actions come through the context rather than as an argument because
    they are markup (buttons, a search box), which a tag argument cannot
    carry.
    """
    return {
        'title': title,
        'subtitle': subtitle,
        'header_actions': context.get('header_actions'),
    }
