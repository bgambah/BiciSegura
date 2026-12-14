"""IP real del cliente cuando hay un proxy o CDN que la entrega en una cabecera de confianza."""
import ipaddress

from django.conf import settings


class ClientIPMiddleware:
    """Si CLIENT_IP_HEADER está definida (p. ej. HTTP_CF_CONNECTING_IP), usa su valor como REMOTE_ADDR.

    Así los límites de tasa y los registros ven a cada persona y no la IP del proxy. Solo debe activarse cuando
    ese proxy sobrescribe la cabecera (no la acepta del cliente) y la aplicación no es accesible sin pasar por él.
    Un valor que no sea una IP válida se ignora.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        header = settings.CLIENT_IP_HEADER
        if header:
            value = request.META.get(header, '').split(',')[0].strip()
            try:
                request.META['REMOTE_ADDR'] = str(ipaddress.ip_address(value))
            except ValueError:
                pass
        return self.get_response(request)
