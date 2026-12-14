"""Pruebas de RF-04, RF-13, RF-18 y RNF-05 a RNF-09: seguridad, privacidad y ajuste por pendiente."""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from urllib.error import URLError

from django.conf import settings
from django.contrib.gis.geos import LineString, Point
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from bicisegura_api.security import INSECURE_DB_PASSWORD, INSECURE_SECRET_KEY, check_deployment
from .models import Bikeway, IncidentReport, ReportFlag, ReportVote, Route, RouteSearch, Trip, User
from .slope import climb_effect, sample_route
from .providers import MapServiceUnavailable
from .services import _climbs

FAST_HASH = override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                              ELEVATION_API_URL='')
STRONG_SECRET = 'x' * 60


class SlopeAdjustmentTests(TestCase):
    """RF-13: el tiempo se ajusta en tramos con pendiente mayor al 5 %."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('ciclista@example.com', 'Ciclista', 'P3dalear-volando-2026')
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.line = [(-74.09, 4.61), (-74.07, 4.61)]          # unos 2,2 km
        self.body = {'origin': {'lat': 4.61, 'lng': -74.09}, 'destination': {'lat': 4.61, 'lng': -74.07}}

    def test_flat_and_descending_routes_have_no_penalty(self):
        self.assertEqual(climb_effect([2600.0] * 20, 100), (0, 0))
        self.assertEqual(climb_effect([2600.0 - 10 * i for i in range(20)], 100), (0, 0))

    def test_gentle_climb_below_threshold_is_not_penalised_but_counts_as_ascent(self):
        ascent, extra = climb_effect([2600.0 + 4 * i for i in range(20)], 100)   # 4 %
        self.assertEqual((ascent, extra), (76, 0))

    def test_steep_climb_adds_time_and_never_goes_below_minimum_speed(self):
        _, moderate = climb_effect([2600.0 + 8 * i for i in range(20)], 100)    # 8 %
        _, brutal = climb_effect([2600.0 + 30 * i for i in range(20)], 100)     # 30 %
        self.assertGreater(moderate, 0)
        self.assertGreater(brutal, moderate)
        # A 5 km/h mínimos, 19 tramos de 100 m tardan como máximo 19 * 100 / (5 / 3.6) s.
        self.assertLessEqual(brutal + round(1900 / (15 / 3.6)), round(1900 / (5 / 3.6)) + 1)

    def test_samples_are_evenly_spaced_and_capped(self):
        points, spacing = sample_route(self.line)
        self.assertGreaterEqual(len(points), 18)
        self.assertAlmostEqual(spacing, 2200 / (len(points) - 1), delta=40)
        self.assertEqual(points[0], self.line[0])
        self.assertAlmostEqual(points[-1][0], self.line[-1][0], places=6)
        long_line = [(-74.2, 4.5), (-74.0, 4.8)]
        self.assertEqual(len(sample_route(long_line)[0]), 100)
        self.assertEqual(sample_route([(-74.1, 4.6)]), ([], 0.0))

    def search(self):
        return self.client.post('/api/routes/search/', self.body, format='json')

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    @patch('core.providers.fetch_json')
    def test_search_adds_climb_time_and_reports_ascent(self, fetch, candidates):
        candidates.return_value = [{'coords': self.line, 'distance_m': 2200, 'duration_s': 520}]
        fetch.side_effect = lambda url, params=None, timeout=10: {
            'elevation': [2600.0 + 10 * i for i in range(len(params['latitude'].split(',')))]}
        with override_settings(ELEVATION_API_URL='https://elevation.test/v1/elevation'):
            result = self.search()
        self.assertEqual(result.status_code, 200, result.data)
        props = result.data['features'][0]['properties']
        base = round(2200 / (15 / 3.6))
        self.assertGreater(props['duration_s'], base + 100)
        self.assertGreater(props['ascent_m'], 100)
        self.assertEqual(fetch.call_args.args[0], 'https://elevation.test/v1/elevation')

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    @patch('core.providers.fetch_json', side_effect=URLError('sin red'))
    def test_unavailable_elevation_service_keeps_the_route_and_does_not_retry_each_time(self, fetch, candidates):
        candidates.return_value = [{'coords': self.line, 'distance_m': 2200, 'duration_s': 520}]
        with override_settings(ELEVATION_API_URL='https://elevation.test/v1/elevation'):
            first = self.search()
            second = self.search()
        self.assertEqual(first.status_code, 200)
        props = first.data['features'][0]['properties']
        self.assertEqual(props['duration_s'], round(2200 / (15 / 3.6)))
        self.assertIsNone(props['ascent_m'])
        self.assertEqual(second.status_code, 200)
        self.assertEqual(fetch.call_count, 1)          # el segundo intento salta el servicio caído

    @patch('core.services.ElevationAdapter')
    def test_one_failed_alternative_does_not_discard_other_elevation_results(self, adapter_class):
        adapter = adapter_class.return_value
        adapter.enabled = True
        adapter.climb.side_effect = [MapServiceUnavailable(), (120, 45)]
        candidates = [{'coords': self.line}, {'coords': self.line}]
        self.assertEqual(_climbs(candidates, 15), [None, (120, 45)])
        self.assertEqual(adapter.climb.call_count, 2)

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    @patch('core.providers.fetch_json')
    def test_empty_elevation_url_disables_the_adjustment(self, fetch, candidates):
        candidates.return_value = [{'coords': self.line, 'distance_m': 2200, 'duration_s': 520}]
        with override_settings(ELEVATION_API_URL=''):
            result = self.search()
        self.assertEqual(result.status_code, 200)
        fetch.assert_not_called()


class SecurityHeaderConfigurationTests(SimpleTestCase):
    def test_csp_allows_the_exact_openstreetmap_tile_host(self):
        from .security_headers import CSP
        self.assertIn('https://tile.openstreetmap.org', CSP)
        self.assertIn('https://*.tile.openstreetmap.org', CSP)



@FAST_HASH
class BikewayLoaderTests(TestCase):
    """RF-18: la importación automática no pisa datos ya cargados."""

    def test_if_empty_skips_when_bikeways_exist(self):
        Bikeway.objects.create(path=LineString((-74.09, 4.61), (-74.08, 4.61), srid=4326))
        out = StringIO()
        with patch('core.management.commands.load_bikeways.official_features') as source:
            call_command('load_bikeways', '--bogota', '--if-empty', stdout=out)
        source.assert_not_called()
        self.assertIn('Ya hay ciclorrutas', out.getvalue())
        self.assertEqual(Bikeway.objects.count(), 1)

    def test_if_empty_imports_when_table_is_empty(self):
        feature = {'type': 'Feature', 'properties': {'OBJECTID': 1},
                   'geometry': {'type': 'LineString', 'coordinates': [[-74.09, 4.61], [-74.08, 4.61]]}}
        with patch('core.management.commands.load_bikeways.official_features', return_value=[feature]):
            call_command('load_bikeways', '--bogota', '--if-empty', stdout=StringIO())
        self.assertEqual(Bikeway.objects.count(), 1)


@FAST_HASH
class SecurityTests(TestCase):
    """RNF-05 a RNF-08: control de acceso, sesiones, inyección y límites de tasa."""

    def setUp(self):
        cache.clear()
        self.credentials = {'email': 'ana@example.com', 'password': 'P3dalear-volando-2026'}
        self.ana = User.objects.create_user(full_name='Ana', **self.credentials)
        self.beto = User.objects.create_user('beto@example.com', 'Beto', 'Fr4ses-para-ciclismo')
        self.admin = User.objects.create_superuser('admin@example.com', 'Admin', 'Ll4ve-interna-administrativa')
        self.client = APIClient()

    def report(self, author=None, **extra):
        return IncidentReport.objects.create(
            author=author or self.ana, type='pothole', severity='high', description='Bache',
            location=Point(-74.08, 4.61, srid=4326), **extra)

    # --- RNF-05: toda ruta privada exige sesión y las de administración exigen rol --------------
    PRIVATE = [
        ('get', '/api/auth/me/'), ('patch', '/api/auth/me/'), ('delete', '/api/auth/me/'),
        ('get', '/api/auth/me/export/'), ('post', '/api/auth/logout/'),
        ('get', '/api/reports/'), ('post', '/api/reports/'), ('get', '/api/reports/mine/'),
        ('get', '/api/reports/nearby/?lat=4.61&lng=-74.08'), ('get', '/api/reports/1/'),
        ('post', '/api/reports/1/confirm/'), ('post', '/api/reports/1/solve/'), ('post', '/api/reports/1/flag/'),
        ('get', '/api/trips/'), ('post', '/api/trips/'), ('patch', '/api/trips/1/'), ('post', '/api/trips/1/reroute/'),
        ('get', '/api/routes/history/'), ('get', '/api/routes/capabilities/'), ('post', '/api/routes/search/'),
        ('get', '/api/routes/1/'), ('get', '/api/zones/unsafe/'), ('get', '/api/bikeways/'),
        ('get', '/api/addresses/suggest/?q=parque'),
        ('get', '/api/management/stats/'), ('get', '/api/management/reports/'), ('get', '/api/management/users/'),
        ('post', '/api/management/reports/1/review/'), ('patch', '/api/management/users/1/'),
    ]
    ADMIN_ONLY = [path for _, path in PRIVATE if path.startswith('/api/management/')]

    def test_every_private_endpoint_rejects_anonymous_users(self):
        for method, path in self.PRIVATE:
            response = getattr(self.client, method)(path, {}, format='json')
            self.assertEqual(response.status_code, 401, f'{method.upper()} {path} -> {response.status_code}')

    def test_cyclists_cannot_use_administration_endpoints(self):
        self.client.force_authenticate(self.ana)
        for method, path in self.PRIVATE:
            if path.startswith('/api/management/'):
                response = getattr(self.client, method)(path, {}, format='json')
                self.assertEqual(response.status_code, 403, f'{method.upper()} {path} -> {response.status_code}')

    def test_public_endpoints_are_only_the_expected_ones(self):
        for method, path in [('get', '/api/health/'), ('get', '/api/privacy/')]:
            self.assertEqual(getattr(self.client, method)(path).status_code, 200)

    def test_a_django_session_cookie_does_not_authenticate_the_api(self):
        """La API solo acepta JWT en la cabecera: no hay sesión por cookie, así que CSRF no la afecta."""
        web = Client()
        self.assertTrue(web.login(username=self.credentials['email'], password=self.credentials['password']))
        self.assertEqual(web.get('/api/auth/me/').status_code, 401)

    # --- Control de acceso a recursos ajenos (IDOR) ------------------------------------------------
    def test_users_cannot_read_or_use_other_peoples_routes_trips_and_history(self):
        route = Route.objects.create(
            kind='safest', origin=Point(-74.09, 4.61, srid=4326), destination=Point(-74.07, 4.61, srid=4326),
            path=LineString((-74.09, 4.61), (-74.07, 4.61), srid=4326), distance_m=2200, duration_s=600,
            safety_index=90, created_by=self.ana)
        trip = Trip.objects.create(user=self.ana, route=route, resumed_at=timezone.now())
        RouteSearch.objects.create(user=self.ana, preference='safest', origin_label='Casa', destination_label='Trabajo')
        self.client.force_authenticate(self.beto)
        self.assertEqual(self.client.get(f'/api/routes/{route.pk}/').status_code, 404)
        listing = self.client.get('/api/trips/').data
        self.assertEqual(len(listing['results'] if isinstance(listing, dict) else listing), 0)
        self.assertEqual(self.client.patch(f'/api/trips/{trip.pk}/', {'status': 'finished'}, format='json').status_code, 404)
        self.assertEqual(self.client.post('/api/trips/', {'route': route.pk, 'status': 'active'}, format='json').status_code, 403)
        self.assertEqual(self.client.get('/api/routes/history/').data, [])

    def test_only_the_author_can_edit_or_delete_a_report(self):
        report = self.report()
        self.client.force_authenticate(self.beto)
        self.assertEqual(self.client.patch(f'/api/reports/{report.pk}/', {'description': 'hack'}, format='json').status_code, 404)
        self.assertEqual(self.client.delete(f'/api/reports/{report.pk}/').status_code, 404)

    def test_role_and_status_cannot_be_escalated_from_the_profile_or_registration(self):
        self.client.force_authenticate(self.ana)
        self.client.patch('/api/auth/me/', {'role': 'administrator', 'status': 'active', 'is_staff': True,
                                            'is_superuser': True}, format='json')
        self.ana.refresh_from_db()
        self.assertEqual((self.ana.role, self.ana.is_staff, self.ana.is_superuser), ('cyclist', False, False))
        anonymous = APIClient()
        created = anonymous.post('/api/auth/register/', {
            'full_name': 'Intruso', 'email': 'intruso@example.com', 'password': 'Un4-clave-larga-segura',
            'privacy_accepted': True, 'role': 'administrator', 'is_superuser': True}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        intruder = User.objects.get(email='intruso@example.com')
        self.assertEqual((intruder.role, intruder.is_superuser), ('cyclist', False))

    # --- RNF-05: sesiones --------------------------------------------------------------------------
    def login(self):
        response = self.client.post('/api/auth/login/', self.credentials, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_logout_revokes_access_and_refresh(self):
        tokens = self.login()
        auth = APIClient()
        auth.credentials(HTTP_AUTHORIZATION=f'Bearer {tokens["access"]}')
        self.assertEqual(auth.get('/api/auth/me/').status_code, 200)
        self.assertEqual(auth.post('/api/auth/logout/').status_code, 204)
        self.assertEqual(auth.get('/api/auth/me/').status_code, 401)
        self.assertEqual(self.client.post('/api/auth/refresh/', {'refresh': tokens['refresh']}, format='json').status_code, 401)

    def test_tokens_expire_and_a_forged_token_is_rejected(self):
        self.assertEqual(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'], timedelta(minutes=30))
        self.assertLessEqual(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'], timedelta(hours=24))
        forged = APIClient()
        forged.credentials(HTTP_AUTHORIZATION='Bearer eyJhbGciOiJIUzI1NiJ9.eyJ1c2VyX2lkIjoxfQ.firma-falsa')
        self.assertEqual(forged.get('/api/auth/me/').status_code, 401)

    def test_changing_the_password_invalidates_every_previous_session(self):
        tokens = self.login()
        old = APIClient()
        old.credentials(HTTP_AUTHORIZATION=f'Bearer {tokens["access"]}')
        self.assertEqual(old.get('/api/auth/me/').status_code, 200)
        self.ana.set_password('Nu3va-clave-despues-del-robo')
        self.ana.save()
        self.assertEqual(old.get('/api/auth/me/').status_code, 401)
        refreshed = self.client.post('/api/auth/refresh/', {'refresh': tokens['refresh']}, format='json')
        if refreshed.status_code == 200:                # si renueva, el acceso nuevo tampoco sirve
            old.credentials(HTTP_AUTHORIZATION=f'Bearer {refreshed.data["access"]}')
            self.assertEqual(old.get('/api/auth/me/').status_code, 401)

    # --- RNF-08: límites de tasa ---------------------------------------------------------------------
    def test_account_lock_after_five_failures(self):
        for _ in range(5):
            self.client.post('/api/auth/login/', {**self.credentials, 'password': 'incorrecta'}, format='json')
        locked = self.client.post('/api/auth/login/', self.credentials, format='json')
        self.assertEqual(locked.status_code, 429)
        self.assertIn('Retry-After', locked)

    def test_login_rate_limit_uses_the_real_client_ip_behind_the_proxy(self):
        rest = {**settings.REST_FRAMEWORK, 'NUM_PROXIES': 1}
        with override_settings(REST_FRAMEWORK=rest):
            def attempt(i, forwarded):
                return self.client.post('/api/auth/login/', {'email': f'nadie{i}@example.com', 'password': 'x' * 10},
                                        format='json', HTTP_X_FORWARDED_FOR=forwarded)
            codes = [attempt(i, f'spoof{i}, 203.0.113.7').status_code for i in range(21)]
            self.assertEqual(codes[:20], [401] * 20)
            self.assertEqual(codes[20], 429)            # inventar IPs a la izquierda no evita el límite
            self.assertEqual(attempt(99, '198.51.100.20').status_code, 401)   # otra persona no se ve afectada

    def test_registration_is_rate_limited(self):
        codes = []
        for i in range(11):
            codes.append(self.client.post('/api/auth/register/', {
                'full_name': f'Persona {i}', 'email': f'persona{i}@example.com',
                'password': 'Un4-clave-larga-segura', 'privacy_accepted': True}, format='json').status_code)
        self.assertEqual(codes[:10], [201] * 10)
        self.assertEqual(codes[10], 429)

    def test_route_search_is_rate_limited_per_account(self):
        self.client.force_authenticate(self.ana)
        codes = [self.client.post('/api/routes/search/', {}, format='json').status_code for _ in range(31)]
        self.assertEqual(set(codes[:30]), {400})
        self.assertEqual(codes[30], 429)
        self.client.force_authenticate(self.beto)
        self.assertEqual(self.client.post('/api/routes/search/', {}, format='json').status_code, 400)

    def test_report_creation_is_limited_to_five_per_hour(self):
        self.client.force_authenticate(self.ana)
        codes = []
        for i in range(6):
            codes.append(self.client.post('/api/reports/', {
                'type': 'pothole', 'severity': 'low', 'description': f'Bache {i}', 'allow_duplicate': True,
                'location': {'type': 'Point', 'coordinates': [-74.08 + i * 0.01, 4.61]}}, format='json').status_code)
        self.assertEqual(codes, [201] * 5 + [429])

    # --- RNF-06: inyección y XSS ---------------------------------------------------------------------
    def test_sql_injection_payloads_do_not_break_or_widen_queries(self):
        self.report()
        self.client.force_authenticate(self.admin)
        payloads = ["' OR '1'='1", "1; DROP TABLE core_user;--", "%27%20OR%201=1--", '") OR 1=1 --']
        with patch('core.views.AddressSearchAdapter.suggestions', return_value=[]):   # sin red externa
            for payload in payloads:
                for url in ('/api/reports/?type=', '/api/reports/?severity=', '/api/reports/?days=',
                            '/api/management/users/?q=', '/api/management/users/?status=',
                            '/api/addresses/suggest/?q=', '/api/bikeways/?bbox=', '/api/zones/unsafe/?threshold='):
                    response = self.client.get(url + payload)
                    self.assertLess(response.status_code, 500, f'{url}{payload} -> {response.status_code}')
        self.assertEqual(self.client.get('/api/reports/?type=' + payloads[0]).data['features'], [])
        self.assertEqual(User.objects.count(), 3)

    def test_script_in_descriptions_is_stored_as_inert_json_text(self):
        self.client.force_authenticate(self.ana)
        script = '<img src=x onerror=alert(1)><script>alert(1)</script>'
        created = self.client.post('/api/reports/', {
            'type': 'other', 'severity': 'low', 'description': script,
            'location': {'type': 'Point', 'coordinates': [-74.08, 4.61]}}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        response = self.client.get('/api/reports/')
        self.assertTrue(response['Content-Type'].startswith('application/json'))
        self.assertEqual(response.data['features'][0]['properties']['description'], script)
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')



class PasswordStorageTests(TestCase):
    """RNF-04: con la configuración real las contraseñas se guardan con el hash de Django, nunca en claro."""

    def test_passwords_are_stored_with_pbkdf2_and_never_in_plain_text(self):
        user = User.objects.create_user('hash@example.com', 'Hash', 'P3dalear-volando-2026')
        stored = User.objects.get(pk=user.pk).password
        self.assertTrue(stored.startswith('pbkdf2_sha256$'), stored)
        self.assertNotIn('P3dalear', stored)
        self.assertTrue(user.check_password('P3dalear-volando-2026'))


class DeploymentCheckTests(SimpleTestCase):
    def test_development_defaults_are_accepted_only_on_localhost(self):
        check_deployment(INSECURE_SECRET_KEY, INSECURE_DB_PASSWORD, ['localhost', '127.0.0.1', 'api'], True)
        check_deployment(INSECURE_SECRET_KEY, INSECURE_DB_PASSWORD, [], True)

    def test_default_secrets_are_rejected_when_exposed_or_without_debug(self):
        for hosts, debug in ((['bici.example.com'], False), (['192.168.1.20'], False), ([], False)):
            with self.assertRaises(ImproperlyConfigured, msg=(hosts, debug)):
                check_deployment(INSECURE_SECRET_KEY, INSECURE_DB_PASSWORD, hosts, debug)

    def test_debug_cannot_be_exposed_even_with_strong_secrets(self):
        with self.assertRaises(ImproperlyConfigured):
            check_deployment(STRONG_SECRET, 'clave-larga-de-base', ['bici.example.com'], True)

    def test_strong_configuration_is_accepted_and_weak_secrets_are_not(self):
        check_deployment(STRONG_SECRET, 'clave-larga-de-base', ['bici.example.com'], False)
        with self.assertRaises(ImproperlyConfigured):
            check_deployment('corta', 'clave-larga-de-base', ['bici.example.com'], False)
        with self.assertRaises(ImproperlyConfigured):
            check_deployment(STRONG_SECRET, '', ['bici.example.com'], False)

    def test_secrets_are_not_hardcoded_outside_the_known_development_defaults(self):
        from pathlib import Path
        text = (Path(settings.BASE_DIR) / 'bicisegura_api' / 'settings.py').read_text(encoding='utf-8')
        self.assertEqual(text.count('django-insecure-'), 0)   # la clave de desarrollo vive solo en security.py


@FAST_HASH
class PrivacyTests(TestCase):
    """RNF-09: consentimiento, historial privado, autor anónimo, acceso, borrado y conservación."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.ana = User.objects.create_user('ana@example.com', 'Ana', 'P3dalear-volando-2026')
        self.beto = User.objects.create_user('beto@example.com', 'Beto', 'Fr4ses-para-ciclismo')

    def register(self, **extra):
        return self.client.post('/api/auth/register/', {
            'full_name': 'Carla', 'email': 'carla@example.com', 'password': 'Un4-clave-larga-segura',
            'privacy_accepted': True, **extra}, format='json')

    def test_registration_requires_consent_and_records_when_and_which_version(self):
        refused = self.register(privacy_accepted=False)
        self.assertEqual(refused.status_code, 400)
        self.assertFalse(User.objects.filter(email='carla@example.com').exists())
        before = timezone.now()
        self.assertEqual(self.register().status_code, 201)
        carla = User.objects.get(email='carla@example.com')
        self.assertGreaterEqual(carla.privacy_consent_at, before)
        self.assertEqual(carla.privacy_policy_version, settings.PRIVACY_POLICY_VERSION)
        self.client.force_authenticate(carla)
        me = self.client.get('/api/auth/me/').data
        self.assertEqual(me['privacy_policy_version'], settings.PRIVACY_POLICY_VERSION)
        self.client.patch('/api/auth/me/', {'privacy_policy_version': 'otra'}, format='json')
        carla.refresh_from_db()
        self.assertEqual(carla.privacy_policy_version, settings.PRIVACY_POLICY_VERSION)

    def test_policy_is_public_and_names_operator_contact_and_retention(self):
        data = self.client.get('/api/privacy/').data
        self.assertEqual(data['version'], settings.PRIVACY_POLICY_VERSION)
        for key in ('operator', 'contact_email', 'history_retention_days'):
            self.assertTrue(data[key], key)
        self.assertNotIn('backup_retention_count', data)

    def test_public_reports_never_reveal_the_author(self):
        report = IncidentReport.objects.create(author=self.ana, type='theft', severity='high', description='Robo',
                                               location=Point(-74.08, 4.61, srid=4326))
        self.client.force_authenticate(self.beto)
        for url in ('/api/reports/', f'/api/reports/{report.pk}/', '/api/reports/nearby/?lat=4.61&lng=-74.08'):
            body = str(self.client.get(url).content)
            for secret in ('Ana', 'ana@example.com', '"author"'):
                self.assertNotIn(secret, body, f'{url} revela {secret}')

    def test_route_history_and_export_only_contain_the_owners_data(self):
        route = Route.objects.create(
            kind='safest', origin=Point(-74.09, 4.61, srid=4326), destination=Point(-74.07, 4.61, srid=4326),
            path=LineString((-74.09, 4.61), (-74.07, 4.61), srid=4326), distance_m=2200, duration_s=600,
            safety_index=90, created_by=self.ana)
        Trip.objects.create(user=self.ana, route=route, resumed_at=timezone.now(), name='Mi recorrido')
        RouteSearch.objects.create(user=self.ana, preference='safest', origin_label='Casa Ana', destination_label='Oficina')
        report = IncidentReport.objects.create(author=self.ana, type='pothole', severity='low', description='Bache de Ana',
                                               location=Point(-74.08, 4.61, srid=4326))
        ReportVote.objects.create(report=report, user=self.beto, kind='confirm')
        ReportFlag.objects.create(report=report, reporter=self.beto, reason='Prueba de Beto')

        self.client.force_authenticate(self.ana)
        mine = self.client.get('/api/auth/me/export/')
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(mine['Cache-Control'], 'no-store')
        self.assertIn('attachment', mine['Content-Disposition'])
        data = mine.json()
        self.assertEqual(data['profile']['email'], 'ana@example.com')
        self.assertEqual([t['name'] for t in data['trips']], ['Mi recorrido'])
        self.assertEqual(data['route_searches'][0]['origin_label'], 'Casa Ana')
        self.assertEqual(data['reports'][0]['description'], 'Bache de Ana')
        self.assertNotIn('beto', str(data).lower())
        self.assertNotIn('password', str(data).lower())

        self.client.force_authenticate(self.beto)
        theirs = self.client.get('/api/auth/me/export/').json()
        self.assertEqual((theirs['trips'], theirs['route_searches'], theirs['reports']), ([], [], []))
        self.assertEqual(len(theirs['votes']), 1)
        self.assertEqual(len(theirs['flags']), 1)
        self.assertNotIn('Ana', str(theirs))
        self.assertEqual(self.client.get('/api/routes/history/').data, [])

    def test_export_is_rate_limited(self):
        self.client.force_authenticate(self.ana)
        codes = [self.client.get('/api/auth/me/export/').status_code for _ in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])

    def test_deleting_the_account_erases_personal_data_and_keeps_reports_anonymous(self):
        route = Route.objects.create(
            kind='safest', origin=Point(-74.09, 4.61, srid=4326), destination=Point(-74.07, 4.61, srid=4326),
            path=LineString((-74.09, 4.61), (-74.07, 4.61), srid=4326), distance_m=2200, duration_s=600,
            safety_index=90, created_by=self.ana)
        Trip.objects.create(user=self.ana, route=route, resumed_at=timezone.now())
        RouteSearch.objects.create(user=self.ana, preference='safest', origin_label='Casa', destination_label='Oficina')
        report = IncidentReport.objects.create(author=self.ana, type='pothole', severity='low', description='Bache',
                                               location=Point(-74.08, 4.61, srid=4326))
        self.client.force_authenticate(self.ana)
        refused = self.client.delete('/api/auth/me/', {'current_password': 'incorrecta', 'confirm': True}, format='json')
        self.assertEqual(refused.status_code, 400)
        done = self.client.delete('/api/auth/me/', {'current_password': 'P3dalear-volando-2026', 'confirm': True}, format='json')
        self.assertEqual(done.status_code, 204)
        self.assertFalse(User.objects.filter(email='ana@example.com').exists())
        self.assertEqual((Trip.objects.count(), RouteSearch.objects.count(), Route.objects.count()), (0, 0, 0))
        report.refresh_from_db()
        self.assertIsNone(report.author_id)

    def test_history_older_than_the_retention_period_is_purged_and_recent_history_is_kept(self):
        def make(created):
            route = Route.objects.create(
                kind='safest', origin=Point(-74.09, 4.61, srid=4326), destination=Point(-74.07, 4.61, srid=4326),
                path=LineString((-74.09, 4.61), (-74.07, 4.61), srid=4326), distance_m=2200, duration_s=600,
                safety_index=90, created_by=self.ana)
            search = RouteSearch.objects.create(user=self.ana, preference='safest')
            route.search = search
            route.save()
            trip = Trip.objects.create(user=self.ana, route=route, resumed_at=created)
            old = {'created_at': created}
            Route.objects.filter(pk=route.pk).update(**old)
            RouteSearch.objects.filter(pk=search.pk).update(**old)
            Trip.objects.filter(pk=trip.pk).update(started_at=created)
            return route, search, trip

        now = timezone.now()
        old_route, old_search, old_trip = make(now - timedelta(days=settings.HISTORY_RETENTION_DAYS + 5))
        new_route, new_search, new_trip = make(now - timedelta(days=10))
        out = StringIO()
        call_command('maintain_reports', stdout=out)
        self.assertFalse(Trip.objects.filter(pk=old_trip.pk).exists())
        self.assertFalse(RouteSearch.objects.filter(pk=old_search.pk).exists())
        self.assertFalse(Route.objects.filter(pk=old_route.pk).exists())
        self.assertTrue(Trip.objects.filter(pk=new_trip.pk).exists())
        self.assertTrue(RouteSearch.objects.filter(pk=new_search.pk).exists())
        self.assertTrue(Route.objects.filter(pk=new_route.pk).exists())
        self.assertIn('Historial vencido: 1 recorridos, 1 búsquedas, 1 rutas', out.getvalue())


@FAST_HASH
class PasswordRecoveryEmailTests(TestCase):
    """RF-04: el enlace se envía por el backend de correo configurado y apunta al sitio configurado."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('ana@example.com', 'Ana', 'P3dalear-volando-2026')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                       FRONTEND_URL='https://bici.example.com', DEFAULT_FROM_EMAIL='no-responder@bici.example.com')
    def test_link_uses_configured_site_sender_and_does_not_reveal_unknown_accounts(self):
        from django.core import mail
        client = APIClient()
        known = client.post('/api/auth/password/reset/', {'email': 'ana@example.com'}, format='json')
        unknown = client.post('/api/auth/password/reset/', {'email': 'nadie@example.com'}, format='json')
        self.assertEqual((known.status_code, unknown.status_code), (200, 200))
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].from_email, 'no-responder@bici.example.com')
        self.assertEqual(mail.outbox[0].to, ['ana@example.com'])
        self.assertIn('https://bici.example.com/restablecer?uid=', mail.outbox[0].body)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', PASSWORD_RESET_TIMEOUT=-1)
    def test_expired_link_is_rejected(self):
        from django.core import mail
        from urllib.parse import parse_qs, urlparse
        client = APIClient()
        client.post('/api/auth/password/reset/', {'email': 'ana@example.com'}, format='json')
        values = {k: v[0] for k, v in parse_qs(urlparse(mail.outbox[0].body.split()[-1]).query).items()}
        values['password'] = 'Nu3va-clave-despues-del-robo'
        self.assertEqual(client.post('/api/auth/password/reset/confirm/', values, format='json').status_code, 400)

    def test_default_lifetime_is_one_hour(self):
        self.assertEqual(settings.PASSWORD_RESET_TIMEOUT, 3600)


class ClientIPMiddlewareTests(TestCase):
    """Detrás de un CDN que no limpia X-Forwarded-For (Render) la IP real llega en una cabecera propia."""

    def setUp(self):
        cache.clear()

    def call(self, header_value, setting='HTTP_CF_CONNECTING_IP', remote='10.0.0.9'):
        from django.test import RequestFactory
        from .middleware import ClientIPMiddleware
        seen = {}
        middleware = ClientIPMiddleware(lambda request: seen.update(ip=request.META['REMOTE_ADDR']) or None)
        meta = {'REMOTE_ADDR': remote}
        if header_value is not None:
            meta[setting] = header_value
        with override_settings(CLIENT_IP_HEADER=setting):
            middleware(RequestFactory().get('/', **meta))
        return seen['ip']

    def test_valid_header_replaces_the_proxy_address(self):
        self.assertEqual(self.call('203.0.113.9'), '203.0.113.9')
        self.assertEqual(self.call('2001:db8::1'), '2001:db8::1')

    def test_missing_or_invalid_header_keeps_the_connection_address(self):
        for value in (None, '', 'no-es-una-ip', '999.1.1.1', "1.1.1.1'; DROP TABLE x"):
            self.assertEqual(self.call(value), '10.0.0.9', value)

    def test_disabled_by_default(self):
        from django.test import RequestFactory
        from .middleware import ClientIPMiddleware
        seen = {}
        ClientIPMiddleware(lambda r: seen.update(ip=r.META['REMOTE_ADDR']))(
            RequestFactory().get('/', REMOTE_ADDR='10.0.0.9', HTTP_CF_CONNECTING_IP='203.0.113.9'))
        self.assertEqual(seen['ip'], '10.0.0.9')

    def test_login_limit_is_per_person_even_if_x_forwarded_for_is_forged(self):
        client = APIClient()
        with override_settings(CLIENT_IP_HEADER='HTTP_CF_CONNECTING_IP'):
            def attempt(i, real_ip):
                return client.post('/api/auth/login/', {'email': f'nadie{i}@example.com', 'password': 'x' * 10},
                                   format='json', HTTP_CF_CONNECTING_IP=real_ip, HTTP_X_FORWARDED_FOR=f'falsa{i}')
            codes = [attempt(i, '203.0.113.9').status_code for i in range(21)]
            self.assertEqual((codes[:20], codes[20]), ([401] * 20, 429))
            self.assertEqual(attempt(99, '198.51.100.5').status_code, 401)


class FrontendSecurityHeadersTests(SimpleTestCase):
    """Cabeceras del frontend cuando Django lo sirve (despliegue de un solo contenedor)."""

    def run_middleware(self, path):
        from django.http import HttpResponse
        from django.test import RequestFactory
        from .security_headers import FrontendSecurityHeadersMiddleware
        return FrontendSecurityHeadersMiddleware(lambda r: HttpResponse('ok'))(RequestFactory().get(path))

    def test_spa_pages_get_the_policy_but_api_admin_and_static_do_not(self):
        for path in ('/', '/login', '/privacidad', '/rutas/elegir'):
            response = self.run_middleware(path)
            self.assertIn("script-src 'self'", response['Content-Security-Policy'], path)
            self.assertIn('geolocation=(self)', response['Permissions-Policy'])
            self.assertEqual(response['X-Frame-Options'], 'DENY')
        for path in ('/api/health/', '/admin/login/', '/static/admin/css/base.css'):
            self.assertNotIn('Content-Security-Policy', self.run_middleware(path), path)

    def test_policy_allows_only_what_the_app_uses(self):
        from .security_headers import CSP
        self.assertIn("connect-src 'self'", CSP)
        self.assertIn('https://*.tile.openstreetmap.org', CSP)
        self.assertIn("frame-ancestors 'none'", CSP)
        self.assertNotIn("'unsafe-eval'", CSP)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", CSP)


class MergedFeaturesPrivacyTests(TestCase):
    """Rutas favoritas y llegadas (rama f-completas) frente a privacidad, exportación y pendientes."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('ana@example.com', 'Ana', 'P3dalear-volando-2026')

    def route(self, created, favorite=False, with_trip=False):
        route = Route.objects.create(
            kind='safest', origin=Point(-74.09, 4.61, srid=4326), destination=Point(-74.07, 4.61, srid=4326),
            path=LineString((-74.09, 4.61), (-74.07, 4.61), srid=4326), distance_m=2200, duration_s=600,
            safety_index=90, created_by=self.user, is_favorite=favorite)
        Route.objects.filter(pk=route.pk).update(created_at=created)
        if with_trip:
            trip = Trip.objects.create(user=self.user, route=route, resumed_at=created, planned_duration_s=600,
                                       arrived_at_destination=True)
            Trip.objects.filter(pk=trip.pk).update(started_at=created)
        return route

    def test_retention_purge_keeps_favorite_routes(self):
        old = timezone.now() - timedelta(days=settings.HISTORY_RETENTION_DAYS + 30)
        plain, favorite = self.route(old), self.route(old, favorite=True)
        call_command('maintain_reports', stdout=StringIO())
        self.assertFalse(Route.objects.filter(pk=plain.pk).exists())
        self.assertTrue(Route.objects.filter(pk=favorite.pk).exists())

    def test_favorite_keeps_labels_and_route_options_after_search_purge(self):
        old = timezone.now() - timedelta(days=settings.HISTORY_RETENTION_DAYS + 30)
        search = RouteSearch.objects.create(
            user=self.user, preference='safest', origin_label='Casa', destination_label='Universidad',
            route_options={'avoid_fast_roads': True, 'avoid_unpaved': False},
        )
        favorite = self.route(old, favorite=True)
        Route.objects.filter(pk=favorite.pk).update(
            search=search, origin_label='Casa', destination_label='Universidad',
            route_options={'avoid_fast_roads': True, 'avoid_unpaved': False},
        )
        call_command('maintain_reports', stdout=StringIO())
        favorite.refresh_from_db()
        self.assertIsNone(favorite.search_id)
        self.assertEqual(favorite.origin_label, 'Casa')
        self.assertEqual(favorite.destination_label, 'Universidad')
        self.assertEqual(favorite.route_options, {'avoid_fast_roads': True, 'avoid_unpaved': False})

        client = APIClient()
        client.force_authenticate(self.user)
        response = client.get('/api/routes/favorites/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['origin_label'], 'Casa')
        self.assertEqual(response.data[0]['destination_label'], 'Universidad')

        started = client.post('/api/trips/', {'route': favorite.pk}, format='json')
        self.assertEqual(started.status_code, 201, started.data)
        trip = Trip.objects.get(pk=started.data['id'])
        self.assertEqual(trip.route_options, {'avoid_fast_roads': True, 'avoid_unpaved': False})

    def test_export_includes_favorites_and_arrival_data(self):
        search = RouteSearch.objects.create(user=self.user, preference='safest',
                                            origin_label='Casa', destination_label='Oficina')
        favorite = self.route(timezone.now(), favorite=True, with_trip=True)
        Route.objects.filter(pk=favorite.pk).update(search=search)
        client = APIClient()
        client.force_authenticate(self.user)
        data = client.get('/api/auth/me/export/').json()
        self.assertEqual([f['origin_label'] for f in data['favorite_routes']], ['Casa'])
        self.assertEqual(data['trips'][0]['arrived_at_destination'], True)
        self.assertEqual(data['trips'][0]['planned_duration_s'], 600)

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    @patch('core.providers.fetch_json')
    def test_climb_penalty_uses_the_cyclists_own_speed(self, fetch, candidates):
        line = [(-74.09, 4.61), (-74.07, 4.61)]
        candidates.return_value = [{'coords': line, 'distance_m': 2200, 'duration_s': 520}]
        fetch.side_effect = lambda url, params=None, timeout=10: {
            'elevation': [2600.0 + 10 * i for i in range(len(params['latitude'].split(',')))]}

        def duration(fitness):
            cache.clear()
            User.objects.filter(pk=self.user.pk).update(fitness_level=fitness)
            client = APIClient()
            client.force_authenticate(User.objects.get(pk=self.user.pk))
            with override_settings(ELEVATION_API_URL='https://elevation.test/v1/elevation'):
                result = client.post('/api/routes/search/', {'origin': {'lat': 4.61, 'lng': -74.09},
                                                             'destination': {'lat': 4.61, 'lng': -74.07}}, format='json')
            self.assertEqual(result.status_code, 200, result.data)
            return result.data['features'][0]['properties']
        slow, fast = duration('beginner'), duration('advanced')
        self.assertGreater(slow['duration_s'], fast['duration_s'])
        self.assertEqual(slow['ascent_m'], fast['ascent_m'])
        self.assertGreater(slow['ascent_m'], 100)


class RenderLikeConfigurationTests(SimpleTestCase):
    def test_render_generated_secret_and_neon_password_are_accepted(self):
        render_secret = 'rS4xq1b0P7oVw0m5tqk2u6Yh9Jd3NfLzXc8AeGiBvUo='      # 44 caracteres, como los de Render
        self.assertEqual(len(render_secret), 44)
        check_deployment(render_secret, 'npg_Contrasena0Larga', ['bici.onrender.com'], False)
