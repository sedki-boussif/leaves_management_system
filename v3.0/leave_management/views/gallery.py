"""
The components gallery: every shared component in every state, on one page.

A development aid, not a feature. It is reachable only by a superuser and
only when DEBUG is on, so it cannot be opened on the VPS even by an
administrator who knows the URL.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone

from ..models import LeaveRequest, LeaveStatus, User


@login_required
def components_gallery(request):
    """Render one of everything."""
    if not settings.DEBUG or not request.user.is_superuser:
        raise Http404

    today = timezone.localdate()
    now = timezone.now()

    # Unsaved instances: the gallery must not need or create any data.
    def sample(status, days=5, start_offset=5, **extra):
        leave = LeaveRequest(
            user=request.user,
            start_date=today + timedelta(days=start_offset),
            end_date=today + timedelta(days=start_offset + days - 1),
            number_of_days=days,
            status=status,
            **extra,
        )
        return leave

    reviewer = User(first_name='Leila', last_name='Ben Salah', username='rh')

    samples = [
        (
            'En attente RH',
            sample(LeaveStatus.PENDING),
        ),
        (
            'Chez le DG, avec avis RH',
            sample(
                LeaveStatus.HR_APPROVED,
                hr_reviewed_by=reviewer,
                hr_reviewed_at=now - timedelta(days=1),
                hr_notes="Équipe couverte sur la période.",
            ),
        ),
        (
            'Approuvé, avec commentaire du DG',
            sample(
                LeaveStatus.APPROVED,
                hr_reviewed_by=reviewer,
                hr_reviewed_at=now - timedelta(days=3),
                hr_notes="Aucun conflit.",
                ceo_decision_by=reviewer,
                ceo_decision_at=now - timedelta(days=2),
                ceo_notes="Bon congé.",
            ),
        ),
        (
            'Refusé par les RH',
            sample(
                LeaveStatus.REJECTED_BY_HR,
                hr_reviewed_by=reviewer,
                hr_reviewed_at=now - timedelta(days=2),
                hr_notes="Période de forte activité.",
            ),
        ),
        (
            'Refusé par le DG',
            sample(
                LeaveStatus.REJECTED_BY_CEO,
                hr_reviewed_by=reviewer,
                hr_notes="Avis favorable.",
                ceo_decision_by=reviewer,
                ceo_notes="Clôture comptable en cours.",
            ),
        ),
        ('Annulé', sample(LeaveStatus.CANCELLED)),
    ]

    return render(
        request,
        'leave_management/components_gallery.html',
        {
            'statuses': list(LeaveStatus),
            'samples': samples,
            'waited_recently': now - timedelta(hours=5),
            'waited_a_day': now - timedelta(days=1, hours=1),
            'waited_too_long': now - timedelta(days=3),
            'today': today,
            'range_start': today,
            'range_end': today + timedelta(days=5),
            'range_next_year': today.replace(year=today.year + 1),
        },
    )
