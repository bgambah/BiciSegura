import math
from datetime import timedelta

from django.conf import settings
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import LineString, Point, Polygon
from django.contrib.gis.measure import D
from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils import timezone
from rest_framework import viewsets, generics, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from .models import User, IncidentReport, ReportFlag, ReportSubmission, ReportVote, Route, RouteSearch, Trip, Bikeway, VOTE_COOLDOWN
from .report_lifecycle import active_reports
from .rules import DEVIATION_M, DUPLICATE_RADIUS_M, DUPLICATE_WINDOW, REPORTS_PER_HOUR, SOLVE_THRESHOLD, UNSAFE_THRESHOLD
from .permissions import ReportAccess
from .providers import AddressSearchAdapter, MapServiceUnavailable, NoCyclingRoute, NoMatchingCyclingRoute, ValhallaBicycleAdapter, inside_bogota
from .serializers import (
    UserRegistrationSerializer, UserSerializer, IncidentReportSerializer, NearbyMarkerSerializer,
    RouteSerializer, TripSerializer, BikewaySerializer, ReportFlagSerializer,
)
from .route_strategies import ROUTE_STRATEGIES
from .services import plan_routes, refresh_route_metrics, unsafe_zones
from .throttles import DataExportThrottle, RegisterThrottle, RouteSearchThrottle



class RegisterUserView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = UserRegistrationSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [RegisterThrottle]


class PrivacyPolicyView(APIView):
    """GET /api/privacy/ — datos del aviso de privacidad vigente (público: se lee antes de registrarse)."""
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            'version': settings.PRIVACY_POLICY_VERSION,
            'operator': settings.PRIVACY_OPERATOR_NAME,
            'contact_email': settings.PRIVACY_CONTACT_EMAIL,
            'history_retention_days': settings.HISTORY_RETENTION_DAYS,
                    })


class MeExportView(APIView):
    """GET /api/auth/me/export/ — copia de los datos personales de quien consulta (Ley 1581, derecho de acceso)."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [DataExportThrottle]

    def get(self, request):
        user = request.user
        searches = user.route_searches.order_by('-created_at')
        trips = user.trips.select_related('route').order_by('-started_at')
        reports = user.reports.order_by('-created_at')
        data = {
            'exported_at': timezone.now(),
            'policy_version': settings.PRIVACY_POLICY_VERSION,
            'profile': {
                'id': user.pk, 'full_name': user.full_name, 'email': user.email, 'role': user.role,
                'status': user.status, 'bicycle_type': user.bicycle_type, 'fitness_level': user.fitness_level,
                'route_preference': user.route_preference, 'created_at': user.created_at,
                'last_login_at': user.last_login_at,
                'privacy_consent_at': user.privacy_consent_at,
                'privacy_policy_version': user.privacy_policy_version,
            },
            'route_searches': [
                {'id': s.pk, 'created_at': s.created_at, 'preference': s.preference,
                 'origin_label': s.origin_label, 'destination_label': s.destination_label,
                 'route_options': s.route_options}
                for s in searches
            ],
            'favorite_routes': [
                {'id': r.pk, 'kind': r.kind, 'distance_m': r.distance_m,
                 'origin_label': r.origin_label or (r.search.origin_label if r.search else ''),
                 'destination_label': r.destination_label or (r.search.destination_label if r.search else ''),
                 'route_options': r.route_options or (r.search.route_options if r.search_id else {})}
                for r in user.routes.filter(is_favorite=True).select_related('search').order_by('-created_at')
            ],
            'trips': [
                {'id': t.pk, 'name': t.name, 'status': t.status, 'started_at': t.started_at,
                 'finished_at': t.finished_at, 'elapsed_s': t.elapsed_s(),
                 'planned_duration_s': t.planned_duration_s, 'arrived_at_destination': t.arrived_at_destination,
                 'route': {'kind': t.route.kind, 'distance_m': t.route.distance_m,
                           'duration_s': t.route.duration_s, 'safety_index': t.route.safety_index,
                           'origin': {'lat': t.route.origin.y, 'lng': t.route.origin.x},
                           'destination': {'lat': t.route.destination.y, 'lng': t.route.destination.x}}}
                for t in trips
            ],
            'reports': [
                {'id': r.pk, 'type': r.type, 'severity': r.severity, 'description': r.description,
                 'address': r.address, 'state': r.state, 'created_at': r.created_at,
                 'location': {'lat': r.location.y, 'lng': r.location.x}}
                for r in reports
            ],
            'votes': [
                {'report_id': v.report_id, 'kind': v.kind, 'updated_at': v.updated_at}
                for v in user.votes.order_by('-updated_at')
            ],
            'flags': [
                {'report_id': f.report_id, 'reason': f.reason, 'created_at': f.created_at}
                for f in ReportFlag.objects.filter(reporter=user).order_by('-created_at')
            ],
        }
        response = Response(data)
        response['Content-Disposition'] = 'attachment; filename="bicisegura-mis-datos.json"'
        response['Cache-Control'] = 'no-store'
        return response


class MeView(generics.RetrieveUpdateAPIView):
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


    @transaction.atomic
    def delete(self, request):
        user = User.objects.select_for_update().get(pk=request.user.pk)
        if user.is_staff or user.is_superuser or user.role != User.Role.CYCLIST:
            raise PermissionDenied('La eliminación desde el perfil está reservada para cuentas ciclistas.')
        password = request.data.get('current_password')
        if not isinstance(password, str) or not user.check_password(password):
            raise ValidationError({'detail': 'La contraseña actual no es correcta.'})
        if request.data.get('confirm') is not True:
            raise ValidationError({'detail': 'Confirma que deseas eliminar tu cuenta.'})
        report_ids = list(user.votes.values_list('report_id', flat=True))
        user.trips.all().delete()
        user.routes.all().delete()
        user.delete()
        for report in IncidentReport.objects.select_for_update().filter(pk__in=report_ids).order_by('pk'):
            report.confirmation_count = report.votes.filter(kind=ReportVote.Kind.CONFIRM).count()
            report.solved_count = report.votes.filter(kind=ReportVote.Kind.SOLVE).count()
            report.save(update_fields=['confirmation_count', 'solved_count'])
        return Response(status=204)


class IncidentReportViewSet(viewsets.ModelViewSet):
    queryset = IncidentReport.objects.order_by('-created_at', '-pk')
    serializer_class = IncidentReportSerializer
    permission_classes = [ReportAccess]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if self.action in ('update', 'partial_update', 'destroy') and user.is_authenticated:
            return self.queryset.filter(author=user).exclude(
                state=IncidentReport.State.MODERATED,
            ).select_for_update()
        qs = qs.filter(pk__in=active_reports().values('pk'))
        if self.action == 'list':
            p = self.request.query_params  # ?type=theft,pothole&severity=high&days=7
            if p.get('type'):
                qs = qs.filter(type__in=p['type'].split(','))
            if p.get('severity'):
                qs = qs.filter(severity__in=p['severity'].split(','))
            if p.get('days', '').isascii() and p.get('days', '').isdigit() and len(p['days']) <= 3:
                qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=int(p['days'])))
        return qs

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.select_for_update().get(pk=request.user.pk)
        now = timezone.now()
        submissions = list(user.report_submissions.filter(
            created_at__gt=now - timedelta(hours=1),
        ).order_by('created_at').values_list('created_at', flat=True)[:REPORTS_PER_HOUR])
        if len(submissions) == REPORTS_PER_HOUR:
            retry = math.ceil((submissions[0] + timedelta(hours=1) - now).total_seconds())
            return Response({'detail': 'Ya enviaste cinco reportes en la última hora.', 'retry_after_s': retry},
                            status=429, headers={'Retry-After': str(retry)})
        attrs = serializer.validated_data
        duplicate = active_reports(now).filter(
            type=attrs['type'], created_at__gte=now - DUPLICATE_WINDOW,
            location__distance_lte=(attrs['location'], D(m=DUPLICATE_RADIUS_M)),
        ).order_by('-created_at', '-pk').first()
        if duplicate and request.data.get('allow_duplicate') is not True:
            return Response({'detail': 'Hay un reporte reciente del mismo tipo a menos de 50 metros.',
                             'duplicate': self.get_serializer(duplicate).data},
                            status=409)
        serializer.save(author=user)
        ReportSubmission.objects.create(user=user)
        return Response(serializer.data, status=201)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        serializer.save(verified_at=None)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def mine(self, request):
        reports = self.queryset.filter(author=request.user)
        return Response(self.get_serializer(reports, many=True).data)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    @transaction.atomic
    def flag(self, request, pk=None):
        report = self.get_object()
        report = generics.get_object_or_404(IncidentReport.objects.select_for_update(), pk=report.pk)
        if report.state != IncidentReport.State.ACTIVE:
            raise ValidationError({'detail': 'Este reporte ya no está activo.'})
        if report.author_id == request.user.pk:
            raise ValidationError({'detail': 'Puedes editar o borrar tu propio reporte desde el perfil.'})
        serializer = ReportFlagSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _, created = ReportFlag.objects.get_or_create(
            report=report, reporter=request.user, defaults=serializer.validated_data,
        )
        if not created:
            return Response({'detail': 'Ya denunciaste este reporte.'}, status=409)
        return Response({'detail': 'Denuncia enviada a moderación.'}, status=201)

    @action(detail=False, methods=['get'])
    def nearby(self, request):
        """GET /api/reports/nearby/?lat=&lng=&radius=  (radio en metros, por defecto 300, máx. 5000)"""
        try:
            lat = float(request.query_params['lat'])
            lng = float(request.query_params['lng'])
            radius = min(float(request.query_params.get('radius', 300)), 5000)
        except (KeyError, ValueError):
            return Response({'detail': 'Se requieren lat y lng numéricos.'}, status=400)
        if not math.isfinite(radius) or not (0 < radius <= 5000) or not inside_bogota(lng, lat):
            return Response({'detail': 'Las coordenadas deben estar en Bogotá y el radio debe ser positivo.'}, status=400)
        pt = Point(lng, lat, srid=4326)
        qs = (self.get_queryset().filter(location__distance_lte=(pt, D(m=radius)))
              .annotate(distance=Distance('location', pt)).order_by('distance'))
        if request.query_params.get('compact') == '1':
            markers = qs.only('id', 'location', 'type', 'severity')
            return Response(NearbyMarkerSerializer(markers, many=True).data)
        return Response(self.get_serializer(qs, many=True).data)

    def get_serializer_context(self):
        # Los votos de quien consulta, para mostrar "tu voto" y cuánto falta para votar otra vez
        ctx = super().get_serializer_context()
        user = self.request.user
        ctx['my_votes'] = {v.report_id: v for v in ReportVote.objects.filter(user=user)} if user.is_authenticated else {}
        return ctx

    def _vote(self, request, kind):
        """Un voto por usuario, reporte y hora: o "sigue ocurriendo" o "ya se solucionó", nunca las dos a la vez."""
        report = self.get_object()
        with transaction.atomic():
            # Se bloquea el reporte para que dos peticiones simultáneas no voten dos veces
            report = generics.get_object_or_404(IncidentReport.objects.select_for_update(), pk=report.pk)
            if not active_reports().filter(pk=report.pk).exists():
                return Response({'detail': 'Este reporte ya no está activo.'}, status=409)
            if report.author_id == request.user.pk:
                raise ValidationError({'detail': 'Los votos los emiten otros ciclistas.'})
            vote = ReportVote.objects.filter(report=report, user=request.user).first()
            if vote:
                left = VOTE_COOLDOWN - (timezone.now() - vote.updated_at)
                if left.total_seconds() > 0:
                    secs = math.ceil(left.total_seconds())
                    return Response(
                        {'detail': f'Ya votaste en este reporte. Podrás volver a votar en {math.ceil(secs / 60)} min.',
                         'retry_after_s': secs},
                        status=429, headers={'Retry-After': str(secs)})
                vote.kind = kind
                vote.save()   # actualiza la hora del voto
            else:
                ReportVote.objects.create(report=report, user=request.user, kind=kind)
            # Los contadores cuentan usuarios distintos: cada uno tiene un solo voto vigente
            report.confirmation_count = report.votes.filter(kind=ReportVote.Kind.CONFIRM).count()
            report.solved_count = report.votes.filter(kind=ReportVote.Kind.SOLVE).count()
            if report.solved_count >= SOLVE_THRESHOLD:
                report.state = IncidentReport.State.RESOLVED
            fields = ['confirmation_count', 'solved_count', 'state']
            if kind == ReportVote.Kind.CONFIRM:
                report.last_confirmed_at = timezone.now()
                fields.append('last_confirmed_at')
            report.save(update_fields=fields)
        return Response(self.get_serializer(report).data)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def confirm(self, request, pk=None):
        """POST /api/reports/<id>/confirm/  ("Sigue ocurriendo")"""
        return self._vote(request, ReportVote.Kind.CONFIRM)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def solve(self, request, pk=None):
        """POST /api/reports/<id>/solve/  ("Ya se solucionó")"""
        return self._vote(request, ReportVote.Kind.SOLVE)


def _point(data):
    lat, lng = float(data['lat']), float(data['lng'])
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValueError('coordenadas fuera de rango')
    return (lng, lat)


class RouteCapabilitiesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response({'road_options': bool(settings.VALHALLA_ROUTE_URL), 'preference': request.user.route_preference})


def routing_adapter(options, user):
    if settings.VALHALLA_ROUTE_URL and any(options.values()):
        return ValhallaBicycleAdapter(
            avoid_fast_roads=options.get('avoid_fast_roads', False),
            avoid_unpaved=options.get('avoid_unpaved', False),
            bicycle_type=user.bicycle_type, fitness=user.fitness_level,
        )
    if any(options.values()):
        raise ValidationError({'detail': 'Las preferencias de vía requieren configurar Valhalla.'})
    return None


class RouteSearchView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [RouteSearchThrottle]

    def post(self, request):
        try:
            origin, dest = _point(request.data['origin']), _point(request.data['destination'])
        except (KeyError, TypeError, ValueError):
            return Response({'detail': 'Se requieren origin y destination con lat y lng válidos.'}, status=400)
        if not all(inside_bogota(*p) for p in (origin, dest)) or origin == dest:
            raise ValidationError({'detail': 'Elige dos puntos diferentes dentro del área de Bogotá.'})
        preferred = request.data.get('preference', request.user.route_preference)
        if not isinstance(preferred, str) or preferred not in ROUTE_STRATEGIES:
            raise ValidationError({'detail': 'La preferencia de ruta no es válida.'})
        options = {key: request.data.get(key, False) for key in ('avoid_fast_roads', 'avoid_unpaved')}
        if any(type(value) is not bool for value in options.values()):
            raise ValidationError({'detail': 'Las preferencias de vía deben ser verdadero o falso.'})
        provider = routing_adapter(options, request.user)
        try:
            plans = plan_routes(origin, dest, provider=provider, user=request.user)
        except NoMatchingCyclingRoute:
            return Response({'detail': 'No encontramos una alternativa que cumpla las restricciones de vía seleccionadas.'}, status=422)
        except NoCyclingRoute:
            return Response({'detail': 'No encontramos una conexión en bicicleta. Mueve los puntos hacia una vía cercana.'}, status=422)
        except MapServiceUnavailable:
            return Response({'detail': 'El servicio de rutas en bicicleta no está disponible. Inténtalo de nuevo.'}, status=503)

        labels = {}
        for field in ('origin_label', 'destination_label'):
            value = request.data.get(field, '')
            if not isinstance(value, str) or len(value) > 180:
                raise ValidationError({field: 'Usa una etiqueta de hasta 180 caracteres.'})
            labels[field] = value.strip()
        with transaction.atomic():
            search = RouteSearch.objects.create(user=request.user, preference=preferred, route_options=options, **labels)
            routes = Route.objects.bulk_create([
                build_route(request.user, kind, origin, dest, candidate, search=search)
                for kind, candidate in plans
            ])
        routes.sort(key=lambda r: r.kind != preferred)
        return Response(RouteSerializer(routes, many=True).data)


def build_route(user, kind, origin, destination, candidate, search=None, *,
                origin_label='', destination_label='', route_options=None):
    # La ruta conserva sus metadatos aunque la búsqueda asociada se elimine por retención.
    return Route(
        kind=kind, created_by=user, search=search,
        origin_label=origin_label or (search.origin_label if search else ''),
        destination_label=destination_label or (search.destination_label if search else ''),
        route_options=(route_options if route_options is not None else (search.route_options if search else {})),
        origin=Point(*origin, srid=4326), destination=Point(*destination, srid=4326),
        path=LineString(candidate['coords'], srid=4326), distance_m=candidate['distance_m'],
        duration_s=candidate['duration_s'], safety_index=candidate['safety_index'],
        bikeway_pct=candidate['bikeway_pct'], ascent_m=candidate.get('ascent_m'),
    )


class RouteHistoryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        route_refs = Prefetch('routes', queryset=Route.objects.only('pk', 'search_id', 'kind'))
        searches = request.user.route_searches.prefetch_related(route_refs).order_by('-created_at', '-pk')[:3]
        results = []
        for search in searches:
            routes = sorted(search.routes.all(), key=lambda r: (r.kind != search.preference, r.pk))
            if routes:
                results.append({
                    'id': search.pk, 'created_at': search.created_at,
                    'origin_label': search.origin_label, 'destination_label': search.destination_label,
                    'route_ids': [route.pk for route in routes],
                })
        return Response(results)


class AddressThrottle(SimpleRateThrottle):
    scope = 'address_suggestions'
    rate = '30/min'

    def get_cache_key(self, request, view):
        ident = request.user.pk if request.user.is_authenticated else self.get_ident(request)
        return self.cache_format % {'scope': self.scope, 'ident': ident}


class AddressSuggestionsView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [AddressThrottle]

    def get(self, request):
        query = ' '.join(request.query_params.get('q', '').split())
        if not 3 <= len(query) <= 120:
            raise ValidationError({'detail': 'Escribe entre 3 y 120 caracteres.'})
        try:
            return Response(AddressSearchAdapter().suggestions(query))
        except MapServiceUnavailable:
            return Response({'detail': 'Las sugerencias no están disponibles. Marca el punto en el mapa.'}, status=503)


def visible_routes(user):
    return Route.objects.filter(Q(created_by=user) | Q(trips__user=user)).distinct()


class RouteChoicesView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [RouteSearchThrottle]     # recalcula la seguridad de cada ruta: es costoso

    def get(self, request):
        parts = request.query_params.get('ids', '').split(',')
        if len(parts) > 12 or any(not p.isascii() or not p.isdecimal() or len(p) > 18 for p in parts):
            raise ValidationError({'detail': 'Identificadores de ruta inválidos.'})
        ids = list(dict.fromkeys(map(int, parts)))
        saved = {r.pk: r for r in visible_routes(request.user).filter(pk__in=ids)}
        if len(saved) != len(ids):
            return Response({'detail': 'Ruta no disponible.'}, status=404)
        routes = refresh_route_metrics([saved[pk] for pk in ids])
        return Response(RouteSerializer(routes, many=True).data)


class RouteDetailView(generics.RetrieveAPIView):
    
    serializer_class = RouteSerializer
    permission_classes = [permissions.IsAuthenticated]

    def retrieve(self, request, *args, **kwargs):
        route = self.get_object()
        refresh_route_metrics([route])
        return Response(self.get_serializer(route).data)

    def patch(self, request, pk):
        favorite = request.data.get('is_favorite')
        if type(favorite) is not bool:
            raise ValidationError({'detail': 'Indica si la ruta es favorita.'})
        route = generics.get_object_or_404(Route.objects.filter(created_by=request.user), pk=pk)
        Route.objects.filter(pk=route.pk).update(is_favorite=favorite)
        return Response({'is_favorite': favorite})

    def get_queryset(self):
        return visible_routes(self.request.user)


class RouteFavoritesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        favorites = Route.objects.filter(created_by=request.user, is_favorite=True).select_related('search').only(
            'id', 'kind', 'distance_m', 'origin_label', 'destination_label', 'search__origin_label', 'search__destination_label',
        )
        return Response([
            {'id': route.pk, 'kind': route.kind, 'distance_m': route.distance_m,
             'origin_label': route.origin_label or (route.search.origin_label if route.search else ''),
             'destination_label': route.destination_label or (route.search.destination_label if route.search else '')}
            for route in favorites.order_by('-created_at', '-pk')
        ])


class TripViewSet(viewsets.ModelViewSet):
    
    queryset = Trip.objects.all().order_by('-started_at')
    serializer_class = TripSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_queryset(self):
        queryset = super().get_queryset().filter(user=self.request.user)
        if self.action == 'retrieve' and self.request.query_params.get('include_route') == '1':
            return queryset.select_related('route')
        if self.action == 'list' and self.request.query_params.get('recent') == '1':
            return queryset.order_by('-started_at', '-pk')[:3]
        return queryset.select_for_update() if self.action == 'partial_update' else queryset

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        if request.query_params.get('include_route') != '1':
            return super().retrieve(request, *args, **kwargs)
        trip = self.get_object()
        refresh_route_metrics([trip.route])
        return Response({**self.get_serializer(trip).data, 'route_detail': RouteSerializer(trip.route).data})

    def perform_create(self, serializer):
        route = serializer.validated_data['route']
        if route.created_by_id not in (None, self.request.user.pk):
            raise PermissionDenied('Esta ruta pertenece a otra cuenta.')
        serializer.save(user=self.request.user, resumed_at=timezone.now(), planned_duration_s=route.duration_s,
                        route_options=route.route_options or (route.search.route_options if route.search_id else {}))

    def perform_update(self, serializer):
        trip = serializer.instance
        new = serializer.validated_data.get('status')
        extra = {}
        # Solo si cambia el estado se tocan los tiempos: renombrar no debe alterarlos
        if new and new != trip.status:
            if trip.status == Trip.Status.FINISHED:
                raise ValidationError({'status': 'Un recorrido finalizado no se puede reabrir.'})
            now = timezone.now()
            if trip.status == Trip.Status.ACTIVE:   # se cierra el tramo que venía corriendo
                extra.update(accumulated_s=trip.elapsed_s(now), resumed_at=None)
            if new == Trip.Status.ACTIVE:
                extra['resumed_at'] = now
            if new == Trip.Status.FINISHED:
                arrived = self.request.data.get('arrived_at_destination', False)
                if type(arrived) is not bool:
                    raise ValidationError({'detail': 'La confirmación de llegada debe ser un booleano.'})
                extra.update(finished_at=now, arrived_at_destination=arrived)
        serializer.save(**extra)


    @action(detail=True, methods=['post'], throttle_classes=[RouteSearchThrottle])
    def reroute(self, request, pk=None):
        trip = self.get_object()
        if trip.status != Trip.Status.ACTIVE:
            return Response({'detail': 'Solo se recalculan recorridos activos.'}, status=409)
        try:
            origin = _point(request.data['origin'])
            previous = int(request.data['route'])
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValidationError({'detail': 'Envía la posición actual y la ruta que estás siguiendo.'})
        source = trip.route
        destination = source.destination.coords
        if trip.route_id != previous:
            return Response({'detail': 'El recorrido ya cambió de ruta.'}, status=409)
        if not inside_bogota(*origin):
            raise ValidationError({'detail': 'La posición actual está fuera del área de Bogotá.'})
        from .services import route_distance_m
        if route_distance_m(origin, source.path.coords) <= DEVIATION_M or origin == destination:
            return Response(status=204)
        try:
            plans = plan_routes(origin, destination, provider=routing_adapter(trip.route_options, request.user), user=request.user)
        except NoMatchingCyclingRoute:
            return Response({'detail': 'No hay una alternativa desde tu ubicación que cumpla las restricciones de vía.'}, status=422)
        except NoCyclingRoute:
            return Response({'detail': 'No hay un trazado alternativo desde tu ubicación.'}, status=422)
        except MapServiceUnavailable:
            return Response({'detail': 'El motor ciclista está temporalmente fuera de servicio.'}, status=503)
        _, candidate = next(plan for plan in plans if plan[0] == Route.Kind.SAFEST)
        with transaction.atomic():
            current = generics.get_object_or_404(Trip.objects.select_for_update(), user=request.user, pk=pk)
            if current.status != Trip.Status.ACTIVE or current.route_id != source.pk:
                return Response({'detail': 'El recorrido cambió mientras se calculaba la ruta.'}, status=409)
            replacement = build_route(request.user, Route.Kind.SAFEST, origin, destination, candidate,
                                      origin_label=source.origin_label, destination_label=source.destination_label,
                                      route_options=trip.route_options)
            replacement.save()
            current.route = replacement
            current.save(update_fields=['route'])
        return Response({'trip': self.get_serializer(current).data, 'route': RouteSerializer(replacement).data})


class UnsafeZonesView(APIView):

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        raw = request.query_params.get('threshold', str(UNSAFE_THRESHOLD))
        threshold = int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 3 else UNSAFE_THRESHOLD
        heat = request.query_params.get('heat') == '1'
        return Response(unsafe_zones(threshold, include_all=heat, bbox=parse_bbox(request) if heat else None))


class BikewayListView(generics.ListAPIView):
    """GET /api/bikeways/?bbox=minLng,minLat,maxLng,maxLat"""
    queryset = Bikeway.objects.all()
    serializer_class = BikewaySerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        bbox = parse_bbox(self.request)
        if bbox:
            polygon = Polygon.from_bbox(bbox)
            polygon.srid = 4326
            qs = qs.filter(path__intersects=polygon)
        return qs


def parse_bbox(request):
    raw = request.query_params.get('bbox')
    if not raw:
        return None
    try:
        west, south, east, north = (float(value) for value in raw.split(','))
        if not all(map(math.isfinite, (west, south, east, north))) or west >= east or south >= north:
            raise ValueError
    except (TypeError, ValueError):
        raise ValidationError({'bbox': 'Envía minLng,minLat,maxLng,maxLat.'})
    return west, south, east, north
