"""Vigencia común para el mapa, las alertas y el índice de seguridad."""
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import IncidentReport
from .rules import EXPIRATION, HALF_LIFE


def active_reports(now=None):
    now = now or timezone.now()
    return IncidentReport.objects.filter(state=IncidentReport.State.ACTIVE).alias(
        refreshed_at=Coalesce('last_confirmed_at', 'created_at'),
    ).filter(refreshed_at__gt=now - EXPIRATION)


def decay(created_at, now):
    return 0.5 ** max(0, (now - created_at) / HALF_LIFE)


def expire_reports(now=None):
    now = now or timezone.now()
    return IncidentReport.objects.filter(state=IncidentReport.State.ACTIVE).alias(
        refreshed_at=Coalesce('last_confirmed_at', 'created_at'),
    ).filter(refreshed_at__lte=now - EXPIRATION).update(state=IncidentReport.State.EXPIRED)
