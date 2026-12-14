"""Comprobaciones de arranque: los valores de desarrollo solo valen en la máquina local."""
from django.core.exceptions import ImproperlyConfigured

# Valores públicos (están en el repositorio): cualquiera podría usarlos para falsificar sesiones.
INSECURE_SECRET_KEY = 'django-insecure-&g+p@h=5^c-g9dnl3m94e4vli#2yp=)o1%3b9n5e^o#-$ftf_o'
INSECURE_DB_PASSWORD = 'bici_admin'
LOCAL_HOSTS = {'localhost', '127.0.0.1', '[::1]', '::1', 'api', 'testserver'}


def check_deployment(secret_key, db_password, allowed_hosts, debug):
    """Rechaza configuraciones que expondrían la aplicación con credenciales de desarrollo."""
    exposed = [host for host in allowed_hosts if host not in LOCAL_HOSTS]
    problems = []
    if exposed and debug:
        problems.append('DJANGO_DEBUG debe ser False cuando la aplicación se publica fuera de localhost '
                        f'({", ".join(exposed)}). Usa docker-compose.prod.yml.')
    if exposed or not debug:
        if not secret_key or secret_key == INSECURE_SECRET_KEY or len(secret_key) < 32:
            problems.append('DJANGO_SECRET_KEY debe ser propia, secreta y de al menos 32 caracteres.')
        if not db_password or db_password == INSECURE_DB_PASSWORD:
            problems.append('DB_PASSWORD debe ser distinta de la de desarrollo.')
        if not allowed_hosts:
            problems.append('DJANGO_ALLOWED_HOSTS no puede estar vacío.')
    if problems:
        raise ImproperlyConfigured('Configuración insegura: ' + ' '.join(problems))
