from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import ReportSubmission, RevokedSession, Route, RouteSearch, Trip
from core.report_lifecycle import expire_reports


def purge_history(now, days):
    """Borra el historial de búsquedas y recorridos más viejo que `days` (política de privacidad, RNF-09)."""
    cutoff = now - timedelta(days=days)
    trips, _ = Trip.objects.filter(started_at__lt=cutoff).delete()
    searches, _ = RouteSearch.objects.filter(created_at__lt=cutoff).delete()
    # Rutas sin recorrido asociado (incluidas las que quedaron atrás tras un recálculo).
    # Las rutas favoritas se conservan: la persona las guardó a propósito y puede quitarlas del perfil.
    routes, _ = Route.objects.filter(created_at__lt=cutoff, trips__isnull=True, is_favorite=False).delete()
    return trips, searches, routes


class Command(BaseCommand):
    help = ('Marca los reportes vencidos, retira sesiones expiradas y borra el historial '
            'de búsquedas y recorridos que superó el plazo de conservación.')

    def handle(self, *args, **options):
        now = timezone.now()
        expired = expire_reports(now)
        cleaned, _ = RevokedSession.objects.filter(expires_at__lte=now).delete()
        ReportSubmission.objects.filter(created_at__lte=now - timedelta(hours=1)).delete()
        trips, searches, routes = purge_history(now, settings.HISTORY_RETENTION_DAYS)
        self.stdout.write(
            f'Reportes expirados: {expired}. Sesiones purgadas: {cleaned}. '
            f'Historial vencido: {trips} recorridos, {searches} búsquedas, {routes} rutas.')
