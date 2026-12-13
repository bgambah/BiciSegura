"""Límites de tasa (RNF-08). Se guardan en la caché compartida de Django."""
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class RegisterThrottle(AnonRateThrottle):
    """Evita crear cuentas en masa desde una misma IP."""
    scope = 'register'
    rate = '10/hour'


class RouteSearchThrottle(UserRateThrottle):
    """El cálculo de rutas consulta servicios externos y es costoso: se limita por cuenta."""
    scope = 'route_search'
    rate = '30/min'


class DataExportThrottle(UserRateThrottle):
    scope = 'data_export'
    rate = '5/hour'
