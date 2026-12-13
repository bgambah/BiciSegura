from django.contrib.auth.password_validation import validate_password
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers
from rest_framework_gis.serializers import GeoFeatureModelSerializer
from .providers import inside_bogota
from .models import User, IncidentReport, Route, Trip, Bikeway, ReportFlag, ReportVote, VOTE_COOLDOWN


class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8, trim_whitespace=False)
    privacy_accepted = serializers.BooleanField(write_only=True)

    class Meta:
        model = User
        fields = ['id', 'full_name', 'email', 'password', 'privacy_accepted', 'role', 'created_at']
        read_only_fields = ['id', 'role', 'created_at']

    def validate(self, attrs):
        if not attrs.pop('privacy_accepted'):
            raise serializers.ValidationError({'privacy_accepted': 'Debes aceptar el aviso de privacidad.'})
        user = User(email=attrs['email'], full_name=attrs['full_name'])
        try:
            validate_password(attrs['password'], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': exc.messages}) from exc
        return attrs

    def create(self, validated_data):
        # Constancia del consentimiento: cuándo y bajo qué versión del aviso se aceptó.
        return User.objects.create_user(
            **validated_data, privacy_consent_at=timezone.now(),
            privacy_policy_version=settings.PRIVACY_POLICY_VERSION,
        )


class UserSerializer(serializers.ModelSerializer):
    reports_count = serializers.SerializerMethodField()
    trips_count = serializers.SerializerMethodField()
    points = serializers.SerializerMethodField()
    reputation = serializers.SerializerMethodField()
    current_password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)

    class Meta:
        model = User
        fields = ['id', 'full_name', 'email', 'role', 'created_at', 'reports_count',
                  'trips_count', 'points', 'reputation', 'current_password', 'is_superuser',
                  'bicycle_type', 'fitness_level', 'route_preference',
                  'privacy_consent_at', 'privacy_policy_version']
        read_only_fields = ['role', 'created_at', 'is_superuser', 'privacy_consent_at', 'privacy_policy_version']

    def validate(self, attrs):
        password = attrs.pop('current_password', '')
        if attrs.get('email', self.instance.email) != self.instance.email:
            if not self.instance.check_password(password):
                raise serializers.ValidationError({'current_password': 'Confirma tu contraseña para cambiar el correo.'})
        return attrs

    def get_reports_count(self, obj):
        return obj.reports.count()

    def get_trips_count(self, obj):
        return obj.trips.count()

    def get_points(self, obj):
        eligible = obj.reports.filter(
            state__in=(IncidentReport.State.ACTIVE, IncidentReport.State.RESOLVED),
        )
        confirmed = ReportVote.objects.filter(
            report__in=eligible, kind=ReportVote.Kind.CONFIRM,
        ).exclude(user=obj)
        verified = eligible.filter(verified_at__isnull=False)
        points = (verified.count() + confirmed.exclude(report__in=verified).values('report_id').distinct().count()) * 5
        points += confirmed.count() * 2
        self.context.setdefault('reputation_points', {})[obj.pk] = points
        return points

    def get_reputation(self, obj):
        points = self.context.setdefault('reputation_points', {}).get(obj.pk)
        if points is None:
            points = self.get_points(obj)
        if points >= 50:
            return 'Referente'
        if points >= 15:
            return 'Colaborador'
        return 'Principiante'


class NearbyMarkerSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = IncidentReport
        geo_field = 'location'
        fields = ['id', 'type', 'severity']


class IncidentReportSerializer(GeoFeatureModelSerializer):
    description = serializers.CharField(max_length=1000)
    is_mine = serializers.SerializerMethodField()
    my_vote = serializers.SerializerMethodField()
    vote_wait_s = serializers.SerializerMethodField()

    class Meta:
        model = IncidentReport
        geo_field = 'location' 
        fields = [
            'id', 'is_mine', 'type', 'severity',
            'description', 'address', 'state', 'confirmation_count',
            'solved_count', 'current_weight', 'created_at', 'my_vote', 'vote_wait_s'
        ]
        read_only_fields = [
            'id', 'state', 'confirmation_count',
            'solved_count', 'current_weight', 'created_at'
        ]

    def get_is_mine(self, obj):
        request = self.context.get('request')
        return bool(request and obj.author_id and obj.author_id == request.user.pk)

    def validate_location(self, point):
        if point.geom_type != 'Point' or point.empty or not inside_bogota(point.x, point.y):
            raise serializers.ValidationError('Ubica el reporte dentro del área de Bogotá.')
        return point

    def _my_vote(self, obj):
        return self.context.get('my_votes', {}).get(obj.pk)

    def get_my_vote(self, obj):
        v = self._my_vote(obj)
        return v.kind if v else None

    def get_vote_wait_s(self, obj):
        v = self._my_vote(obj)
        if not v:
            return 0
        return max(0, int((VOTE_COOLDOWN - (timezone.now() - v.updated_at)).total_seconds()))


class RouteSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = Route
        geo_field = 'path'
        fields = ['id', 'kind', 'distance_m', 'duration_s', 'safety_index', 'bikeway_pct', 'ascent_m',
                  'origin', 'destination', 'is_favorite']


class TripSerializer(serializers.ModelSerializer):
    arrived_at_destination = serializers.BooleanField(read_only=True)
    # Segundos de recorrido hasta este momento, sin contar las pausas (el servidor es quien cuenta)
    elapsed_s = serializers.SerializerMethodField()

    class Meta:
        model = Trip
        fields = ['id', 'route', 'name', 'status', 'started_at', 'finished_at', 'elapsed_s', 'arrived_at_destination']
        read_only_fields = ['id', 'started_at', 'finished_at', 'elapsed_s']

    def validate_route(self, route):
        if self.instance:
            raise serializers.ValidationError('La ruta del recorrido no se puede cambiar.')
        return route

    def validate_status(self, status):
        if self.instance is None and status != Trip.Status.ACTIVE:
            raise serializers.ValidationError('El recorrido debe iniciar en marcha.')
        return status

    def get_elapsed_s(self, obj):
        return obj.elapsed_s()


class BikewaySerializer(GeoFeatureModelSerializer):
    class Meta:
        model = Bikeway
        geo_field = 'path'
        fields = ['id', 'name']


class ReportFlagSerializer(serializers.ModelSerializer):
    reporter_name = serializers.CharField(source='reporter.full_name', read_only=True)

    class Meta:
        model = ReportFlag
        fields = ['id', 'reason', 'reporter_name', 'created_at', 'reviewed_at']
        read_only_fields = ['reviewed_at']


class ModerationReportSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source='author.full_name', read_only=True, default=None)
    flags = ReportFlagSerializer(many=True, read_only=True)
    state = serializers.CharField(read_only=True)

    class Meta:
        model = IncidentReport
        fields = ['id', 'type', 'severity', 'description', 'address', 'state',
                  'author_name', 'flags', 'created_at', 'verified_at']
        read_only_fields = ['created_at', 'verified_at']


class ManagedUserSerializer(serializers.ModelSerializer):
    protected = serializers.SerializerMethodField()

    def get_protected(self, obj):
        return obj.is_superuser or obj.is_staff or obj.role == User.Role.ADMINISTRATOR

    class Meta:
        model = User
        fields = ['id', 'full_name', 'email', 'role', 'status', 'created_at', 'protected']
        read_only_fields = ['full_name', 'email', 'role', 'created_at']
