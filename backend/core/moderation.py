import math
from datetime import timedelta
from collections import Counter

from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.db.models.functions import Abs
from django.utils import timezone
from rest_framework import generics, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Bikeway, IncidentReport, ReportFlag, Trip, User
from .permissions import IsAdministrator
from .serializers import ManagedUserSerializer, ModerationReportSerializer
from .services import CELL_DEG


class AdminPagination(PageNumberPagination):
    page_size = 20


class ModerationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ModerationReportSerializer
    permission_classes = [IsAdministrator]
    pagination_class = AdminPagination

    def get_queryset(self):
        queryset = IncidentReport.objects.select_related('author').prefetch_related(
            'flags__reporter',
        ).order_by('-created_at', '-pk')
        if self.action == 'list' and self.request.query_params.get('scope') != 'all':
            queryset = queryset.filter(flags__isnull=False, flags__reviewed_at__isnull=True).distinct()
        return queryset

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def review(self, request, pk=None):
        decision = request.data.get('decision')
        if decision not in ('validate', 'edit', 'remove'):
            raise serializers.ValidationError({'detail': 'Elige validar, editar o retirar el reporte.'})
        current = self.get_object()
        report = generics.get_object_or_404(IncidentReport.objects.select_for_update(), pk=current.pk)
        now = timezone.now()
        if decision == 'edit':
            changes = self.get_serializer(report, data=request.data, partial=True)
            changes.is_valid(raise_exception=True)
            report = changes.save(verified_at=now, last_confirmed_at=now)
        elif decision == 'remove':
            report.state = IncidentReport.State.MODERATED
            report.verified_at = None
            report.save(update_fields=['state', 'verified_at', 'updated_at'])
        else:
            if report.state == IncidentReport.State.MODERATED:
                report.state = IncidentReport.State.ACTIVE
            report.verified_at = now
            report.last_confirmed_at = now
            report.save(update_fields=['state', 'verified_at', 'last_confirmed_at', 'updated_at'])
        report.flags.filter(reviewed_at__isnull=True).update(reviewed_at=now)
        return Response(self.get_serializer(report).data)


class ManagedUserViewSet(viewsets.GenericViewSet):
    queryset = User.objects.order_by('-created_at', '-pk')
    serializer_class = ManagedUserSerializer
    permission_classes = [IsAdministrator]
    pagination_class = AdminPagination

    def list(self, request):
        queryset = self.get_queryset()
        query = request.query_params.get('q', '').strip()[:100]
        if query:
            queryset = queryset.filter(Q(email__icontains=query) | Q(full_name__icontains=query))
        status = request.query_params.get('status')
        if status in User.Status.values:
            queryset = queryset.filter(status=status)
        return self.get_paginated_response(self.get_serializer(self.paginate_queryset(queryset), many=True).data)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        user = generics.get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
        if user.role == User.Role.ADMINISTRATOR or user.is_superuser or user.is_staff:
            raise serializers.ValidationError({'detail': 'Las cuentas administrativas se gestionan desde Django.'})
        serializer = self.get_serializer(user, data={'status': request.data.get('status')}, partial=True)
        serializer.is_valid(raise_exception=True)
        if user.status == User.Status.TERMINATED and serializer.validated_data['status'] != User.Status.TERMINATED:
            raise serializers.ValidationError({'detail': 'La baja de una cuenta es definitiva.'})
        serializer.save()
        return Response(serializer.data)


class AdminStatsView(APIView):
    permission_classes = [IsAdministrator]

    def get(self, request):
        incidents = IncidentReport.objects.exclude(state=IncidentReport.State.MODERATED)
        accidents = incidents.filter(type=IncidentReport.Type.ACCIDENT)
        trips = Trip.objects.all()
        tracked = trips.filter(arrived_at_destination__isnull=False)
        arrived = tracked.filter(arrived_at_destination=True)
        tracked_count = tracked.count()
        arrived_count = arrived.count()
        error_s = arrived.filter(planned_duration_s__isnull=False).aggregate(
            value=Avg(Abs(F('accumulated_s') - F('planned_duration_s')))
        )['value']
        cells = Counter(
            (math.floor(point.y / CELL_DEG), math.floor(point.x / CELL_DEG))
            for point in accidents.values_list('location', flat=True)
        )
        return Response({
            'users': User.objects.count(),
            'active_users': User.objects.filter(status=User.Status.ACTIVE).count(),
            'recent_active_users': User.objects.filter(
                status=User.Status.ACTIVE, last_login_at__gte=timezone.now() - timedelta(days=30),
            ).count(),
            'reports': IncidentReport.objects.count(),
            'pending_reports': ReportFlag.objects.filter(reviewed_at__isnull=True).values('report').distinct().count(),
            'finished_trips': trips.filter(status=Trip.Status.FINISHED).count(),
            'routing_effectiveness': {
                'tracked_trips': tracked_count, 'arrivals': arrived_count,
                'arrival_pct': round(100 * arrived_count / tracked_count, 1) if tracked_count else None,
                'mean_time_error_s': round(error_s) if error_s is not None else None,
            },
            'bikeways': Bikeway.objects.count(),
            'reports_by_type': list(incidents.values('type').annotate(total=Count('pk')).order_by('-total', 'type')),
            'route_choices': list(Trip.objects.values(kind=F('route__kind')).annotate(total=Count('pk')).order_by('-total')),
            'hotspots': [
                {'lat': round((lat + 0.5) * CELL_DEG, 5),
                 'lng': round((lng + 0.5) * CELL_DEG, 5), 'total': total}
                for (lat, lng), total in cells.most_common(5)
            ],
        })
