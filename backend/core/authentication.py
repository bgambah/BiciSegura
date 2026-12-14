from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import RevokedSession


def session_key(token):
    return token.get('session', token['jti'])


def require_active_session(token):
    if RevokedSession.objects.filter(pk=session_key(token)).exists():
        raise AuthenticationFailed('La sesión ya se cerró.')


class SessionJWTAuthentication(JWTAuthentication):
    def get_validated_token(self, raw_token):
        token = super().get_validated_token(raw_token)
        require_active_session(token)
        return token
