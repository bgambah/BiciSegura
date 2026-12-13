import logging
from datetime import UTC, datetime
from smtplib import SMTPException
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from .authentication import require_active_session, session_key
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .rules import LOGIN_ATTEMPTS, LOGIN_LOCK
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .models import RevokedSession, User


security_log = logging.getLogger('bicisegura.security')


class PasswordResetThrottle(AnonRateThrottle):
    scope = 'password_reset'
    rate = '10/hour'


class PasswordResetRequestView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PasswordResetThrottle]

    def post(self, request):
        if settings.EMAIL_BACKEND == 'django.core.mail.backends.dummy.EmailBackend':
            return Response({'detail': 'El envío de correos aún no está configurado.'}, status=503)
        form = serializers.Serializer(data=request.data)
        form.fields['email'] = serializers.EmailField(max_length=254)
        form.is_valid(raise_exception=True)
        user = User.objects.filter(email=form.validated_data['email'], status=User.Status.ACTIVE).first()
        if user and user.has_usable_password():
            params = urlencode({
                'uid': urlsafe_base64_encode(force_bytes(user.pk)),
                'token': default_token_generator.make_token(user),
            })
            url = f'{settings.FRONTEND_URL}/restablecer?{params}'
            try:
                send_mail('Restablece tu contraseña de BiciSegura',
                          f'El enlace es válido por una hora. Abre este enlace para crear una contraseña nueva: {url}',
                          settings.DEFAULT_FROM_EMAIL, [user.email])
            except (SMTPException, OSError) as exc:
                logging.getLogger(__name__).error('Error al enviar el correo de recuperación: %s', type(exc).__name__)
        return Response({'detail': 'Si existe una cuenta activa con ese correo, recibirás un enlace.'})


class PasswordResetConfirmView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PasswordResetThrottle]

    @transaction.atomic
    def post(self, request):
        form = serializers.Serializer(data=request.data)
        form.fields['uid'] = serializers.CharField(max_length=50)
        form.fields['token'] = serializers.CharField(max_length=150)
        form.fields['password'] = serializers.CharField(max_length=128, trim_whitespace=False)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        try:
            pk = int(urlsafe_base64_decode(values['uid']))
            user = User.objects.select_for_update().get(pk=pk, status=User.Status.ACTIVE)
        except (ValueError, TypeError, OverflowError, User.DoesNotExist):
            user = None
        if user is None or not default_token_generator.check_token(user, values['token']):
            raise serializers.ValidationError({'detail': 'El enlace ya fue usado, venció o es inválido.'})
        try:
            validate_password(values['password'], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': exc.messages}) from exc
        user.set_password(values['password'])
        user.failed_login_attempts = 0
        user.locked_until = None
        user.save(update_fields=['password', 'failed_login_attempts', 'locked_until'])
        return Response({'detail': 'Contraseña actualizada. Ya puedes iniciar sesión.'})

class SessionRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        require_active_session(self.token_class(attrs['refresh']))
        return super().validate(attrs)


class SessionRefreshView(TokenRefreshView):
    serializer_class = SessionRefreshSerializer


class LoginThrottle(AnonRateThrottle):
    scope = 'login'
    rate = '20/min'


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginThrottle]

    @transaction.atomic
    def post(self, request):
        form = serializers.Serializer(data=request.data)
        form.fields['email'] = serializers.EmailField(max_length=254)
        form.fields['password'] = serializers.CharField(max_length=128, trim_whitespace=False)
        form.is_valid(raise_exception=True)
        email = User.objects.normalize_email(form.validated_data['email'])
        password = form.validated_data['password']
        user = User.objects.select_for_update().filter(email=email).first()
        now = timezone.now()
        denied = {'detail': 'El correo o la contraseña no son válidos.'}
        ip = LoginThrottle().get_ident(request)
        if user is None:
            make_password(password)
            security_log.warning('login_failed unknown_account ip=%s', ip)
            return Response(denied, status=401)
        if user.locked_until and user.locked_until > now:
            security_log.warning('login_blocked user=%s ip=%s', user.pk, ip)
            return Response({'detail': 'Demasiados intentos. Inténtalo en unos minutos.'}, status=429,
                            headers={'Retry-After': str(max(1, int((user.locked_until - now).total_seconds())))})
        if not user.is_active or not user.check_password(password):
            if user.is_active:
                user.failed_login_attempts = (0 if user.locked_until else user.failed_login_attempts) + 1
                user.locked_until = now + LOGIN_LOCK if user.failed_login_attempts >= LOGIN_ATTEMPTS else None
                user.save(update_fields=['failed_login_attempts', 'locked_until'])
                security_log.warning('login_failed user=%s attempts=%s locked=%s ip=%s', user.pk,
                                     user.failed_login_attempts, bool(user.locked_until), ip)
            return Response(denied, status=401)
        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login_at = now
        user.save(update_fields=['failed_login_attempts', 'locked_until', 'last_login_at'])
        refresh = RefreshToken.for_user(user)
        refresh['session'] = refresh['jti']
        refresh['session_exp'] = refresh['exp']
        return Response({'refresh': str(refresh), 'access': str(refresh.access_token)})


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        token = request.auth
        expires = datetime.fromtimestamp(token.get('session_exp', token['exp']), tz=UTC)
        RevokedSession.objects.get_or_create(key=session_key(token), defaults={'expires_at': expires})
        return Response(status=204)
