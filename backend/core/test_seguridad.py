"""Pruebas de seguridad de los datos de usuario (unitarias y de integración).

Ejecutar desde backend/:  python manage.py test core.test_seguridad
"""
from types import SimpleNamespace
from unittest import expectedFailure

from django.contrib.auth.password_validation import validate_password
from django.contrib.gis.geos import LineString, Point
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from .authentication import session_key
from .models import IncidentReport, Route, RouteSearch, Trip, User
from .permissions import IsAdministrator, ReportAccess

PASSWORD = 'P3dalear-volando-2026'


def fake_user(pk=1, role=User.Role.CYCLIST, authenticated=True, active=True, superuser=False):
    return SimpleNamespace(pk=pk, role=role, is_authenticated=authenticated,
                           is_active=active, is_superuser=superuser)


# ---------------------------------------------------------------- Unitarias (sin base de datos)

class PermisosUnitTests(SimpleTestCase):
    def allowed(self, user):
        return IsAdministrator().has_permission(SimpleNamespace(user=user), None)

    def test_solo_un_administrador_activo_administra(self):
        self.assertTrue(self.allowed(fake_user(role=User.Role.ADMINISTRATOR)))
        self.assertTrue(self.allowed(fake_user(superuser=True)))
        self.assertFalse(self.allowed(fake_user()))
        self.assertFalse(self.allowed(fake_user(role=User.Role.ADMINISTRATOR, active=False)))
        self.assertFalse(self.allowed(fake_user(authenticated=False)))

    def test_solo_el_autor_modifica_su_reporte(self):
        report = SimpleNamespace(author_id=1)
        view = SimpleNamespace(action='partial_update')

        def can(pk, method):
            request = SimpleNamespace(user=fake_user(pk=pk), method=method)
            return ReportAccess().has_object_permission(request, view, report)

        self.assertTrue(can(1, 'PATCH'))
        self.assertFalse(can(2, 'PATCH'))
        self.assertFalse(can(2, 'DELETE'))
        self.assertTrue(can(2, 'GET'))


class SesionYContrasenaUnitTests(SimpleTestCase):
    def test_la_sesion_se_identifica_aunque_se_renueve_el_token(self):
        self.assertEqual(session_key({'jti': 'b', 'session': 'a'}), 'a')
        self.assertEqual(session_key({'jti': 'b'}), 'b')

    def test_rechaza_contrasenas_debiles(self):
        user = User(email='ana@example.com', full_name='Ana')
        for weak in ('123', '12345678', 'password', 'ana@example.com'):
            with self.subTest(weak=weak), self.assertRaises(ValidationError):
                validate_password(weak, user)
        validate_password(PASSWORD, user)


# ---------------------------------------------------------------- Integración (API + PostGIS)

class AlmacenamientoTests(TestCase):
    def test_registro_guarda_hash_y_nunca_devuelve_la_contrasena(self):
        cache.clear()
        response = APIClient().post('/api/auth/register/', {
            'full_name': 'Ana', 'email': 'ana@example.com', 'password': PASSWORD,
            'privacy_accepted': True,
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn('password', response.data)
        user = User.objects.get(email='ana@example.com')
        self.assertNotIn(PASSWORD, user.password)
        self.assertTrue(user.password.startswith('pbkdf2_sha256$'))
        self.assertIsNotNone(user.privacy_consent_at)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PrivacidadEntreCuentasTests(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = User.objects.create_user('ana@example.com', 'Ana', PASSWORD)
        self.beto = User.objects.create_user('beto@example.com', 'Beto', PASSWORD)
        self.search = RouteSearch.objects.create(
            user=self.ana, preference='safest', origin_label='Casa de Ana', destination_label='Trabajo')
        self.route = Route.objects.create(
            kind='safest', search=self.search, created_by=self.ana,
            origin=Point(-74.08, 4.61), destination=Point(-74.07, 4.62),
            path=LineString((-74.08, 4.61), (-74.07, 4.62)),
            distance_m=1500, duration_s=360, safety_index=90)
        self.trip = Trip.objects.create(user=self.ana, route=self.route)
        self.report = IncidentReport.objects.create(
            author=self.ana, type='pothole', severity='high', description='Bache',
            location=Point(-74.08, 4.61))
        self.client = APIClient()

    def login(self, user):
        self.client.force_authenticate(user)

    def test_sin_sesion_no_hay_datos_privados(self):
        for url in ('/api/auth/me/', '/api/trips/', '/api/routes/history/',
                    '/api/routes/favorites/', f'/api/routes/{self.route.pk}/',
                    '/api/management/users/'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 401)

    def test_otra_cuenta_no_ve_ni_cambia_rutas_ni_recorridos(self):
        self.login(self.beto)
        route, trip = f'/api/routes/{self.route.pk}/', f'/api/trips/{self.trip.pk}/'
        self.assertEqual(self.client.get(route).status_code, 404)
        self.assertEqual(self.client.get(trip).status_code, 404)
        self.assertEqual(self.client.get('/api/routes/choices/', {'ids': self.route.pk}).status_code, 404)
        self.assertEqual(self.client.patch(route, {'is_favorite': True}, format='json').status_code, 404)
        self.assertEqual(self.client.patch(trip, {'name': 'x'}, format='json').status_code, 404)
        self.assertEqual(
            self.client.post('/api/trips/', {'route': self.route.pk}, format='json').status_code, 403)
        self.assertNotContains(self.client.get('/api/routes/history/'), 'Casa de Ana')

    def test_un_reporte_publico_no_revela_a_su_autor(self):
        self.login(self.beto)
        for url in (f'/api/reports/{self.report.pk}/', '/api/reports/'):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, 'ana@example.com')
            self.assertNotContains(response, '"author')

    def test_un_ciclista_no_entra_a_la_administracion(self):
        self.login(self.beto)
        for url in ('/api/management/users/', '/api/management/reports/', '/api/management/stats/'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_borrar_la_cuenta_elimina_el_historial_y_anonimiza_reportes(self):
        self.login(self.ana)
        sin_clave = self.client.delete('/api/auth/me/', {'confirm': True}, format='json')
        self.assertEqual(sin_clave.status_code, 400)
        ok = self.client.delete(
            '/api/auth/me/', {'confirm': True, 'current_password': PASSWORD}, format='json')
        self.assertEqual(ok.status_code, 204)
        self.assertFalse(User.objects.filter(email='ana@example.com').exists())
        self.assertFalse(RouteSearch.objects.exists())
        self.assertFalse(Route.objects.exists())
        self.assertFalse(Trip.objects.exists())
        self.report.refresh_from_db()
        self.assertIsNone(self.report.author)

    def test_recuperar_contrasena_no_revela_si_el_correo_existe(self):
        url = '/api/auth/password/reset/'
        a = self.client.post(url, {'email': 'ana@example.com'}, format='json')
        b = self.client.post(url, {'email': 'nadie@example.com'}, format='json')
        self.assertEqual((a.status_code, a.data), (b.status_code, b.data))

    def test_un_token_alterado_no_sirve(self):
        tokens = self.client.post(
            '/api/auth/login/', {'email': 'ana@example.com', 'password': PASSWORD}, format='json').data
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access'][:-4]}AAAA")
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PanelDjangoTests(TestCase):
    # Falla conocida: /admin/ no bloquea tras intentos fallidos. Quitar el
    # decorador cuando se implemente la protección.

    @expectedFailure
    def test_admin_de_django_bloquea_la_fuerza_bruta(self):
        User.objects.create_superuser('jefe@example.com', 'Jefe', PASSWORD)
        for _ in range(8):
            self.client.post('/admin/login/', {'username': 'jefe@example.com', 'password': 'mala'})
        self.client.post('/admin/login/', {'username': 'jefe@example.com', 'password': PASSWORD})
        self.assertNotIn('_auth_user_id', self.client.session)
