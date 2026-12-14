"""Cabeceras de seguridad del frontend cuando Django lo sirve (despliegue de un solo contenedor, p. ej. Render).

Con nginx (docker-compose) las pone frontend/security-headers.conf; esta es la misma política para el otro caso.
No se aplican a /api/, /admin/ ni /static/: el mapa del panel de Django carga OpenLayers desde un CDN.
"""

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; font-src 'self' data:; connect-src 'self'; "
    "manifest-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
FRONTEND_HEADERS = {
    'Content-Security-Policy': CSP,
    'Permissions-Policy': 'geolocation=(self), camera=(), microphone=(), payment=(), usb=()',
    'Cross-Origin-Opener-Policy': 'same-origin',
    'X-Frame-Options': 'DENY',
}
NOT_FRONTEND = ('/api/', '/admin/', '/static/')


def whitenoise_headers(headers, path, url):
    """Para WHITENOISE_ADD_HEADERS_FUNCTION: archivos de dist/ (index.html, assets, manifiesto)."""
    for name, value in FRONTEND_HEADERS.items():
        headers[name] = value


class FrontendSecurityHeadersMiddleware:
    """Mismas cabeceras para el index.html que entrega Django en las rutas de la aplicación (SPA)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith(NOT_FRONTEND):
            for name, value in FRONTEND_HEADERS.items():
                response.headers.setdefault(name, value)
        return response
