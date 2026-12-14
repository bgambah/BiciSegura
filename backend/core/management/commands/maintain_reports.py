from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import ReportSubmission, RevokedSession
from core.report_lifecycle import expire_reports


class Command(BaseCommand):
    help = 'Marca los reportes vencidos y retira registros de sesiones ya expiradas.'

    def handle(self, *args, **options):
        now = timezone.now()
        expired = expire_reports(now)
        cleaned, _ = RevokedSession.objects.filter(expires_at__lte=now).delete()
        ReportSubmission.objects.filter(created_at__lte=now - timedelta(hours=1)).delete()
        self.stdout.write(f'Reportes expirados: {expired}. Sesiones purgadas: {cleaned}.')
