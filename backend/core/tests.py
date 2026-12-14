from datetime import timedelta
from io import StringIO
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.gis.geos import LineString, Point, Polygon
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from .models import Bikeway, IncidentReport, ReportFlag, Route, RouteSearch, Trip, User
from .providers import AddressSearchAdapter, NoMatchingCyclingRoute, ValhallaBicycleAdapter, _valhalla_shape, inside_bogota, parse_bogota_address


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BiciSeguraFlows(TestCase):
    def setUp(self):
        cache.clear()
        self.credentials = {'email': 'ana@example.com', 'password': 'P3dalear-volando-2026'}
        self.owner = User.objects.create_user(full_name='Ana', **self.credentials)
        self.other = User.objects.create_user('otro@example.com', 'Otro', 'Fr4ses-para-ciclismo')
        self.admin = User.objects.create_superuser('admin@example.com', 'Admin', 'Ll4ve-interna-administrativa')
        self.client = APIClient()

    def report(self, author=None):
        return IncidentReport.objects.create(
            author=author or self.owner, type='pothole', severity='high', description='Bache grande',
            location=Point(-74.08, 4.61, srid=4326),
        )

    def test_compact_nearby_markers_keep_location_and_severity(self):
        self.client.force_authenticate(self.owner)
        report = self.report()
        response = self.client.get('/api/reports/nearby/', {'lat': 4.61, 'lng': -74.08, 'compact': 1})
        self.assertEqual(response.status_code, 200)
        feature = response.data['features'][0]
        self.assertEqual(feature['id'], report.pk)
        self.assertEqual(list(feature['geometry']['coordinates']), [-74.08, 4.61])
        self.assertEqual(feature['properties'], {'type': 'pothole', 'severity': 'high'})

    def test_profile_requires_password_to_change_email_and_ignores_role(self):
        self.client.force_authenticate(self.owner)
        invalid = self.client.patch('/api/auth/me/', {'email': 'nuevo@example.com'}, format='json')
        self.assertEqual(invalid.status_code, 400)
        result = self.client.patch('/api/auth/me/', {
            'full_name': 'Ana María', 'email': 'nuevo@example.com', 'current_password': self.credentials['password'],
            'bicycle_type': 'Urbana', 'fitness_level': 'intermediate', 'route_preference': 'bikeways',
            'role': User.Role.ADMINISTRATOR, 'is_superuser': True,
        }, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['email'], 'nuevo@example.com')
        self.assertEqual(result.data['route_preference'], 'bikeways')
        self.assertEqual(result.data['role'], User.Role.CYCLIST)
        self.assertFalse(result.data['is_superuser'])

    def test_owner_edits_geojson_and_other_user_cannot_modify(self):
        report = self.report()
        url = f'/api/reports/{report.pk}/'
        self.assertEqual(self.client.delete(url).status_code, 401)
        self.client.force_authenticate(self.other)
        public = self.client.get(url)
        self.assertFalse(public.data['properties']['is_mine'])
        self.assertNotIn('author', public.data['properties'])
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.client.force_authenticate(self.owner)
        update = self.client.patch(url, {'type': 'Feature', 'properties': {'description': 'Corregido'}}, format='json')
        self.assertEqual(update.status_code, 200, update.data)
        self.assertEqual(update.data['properties']['description'], 'Corregido')
        self.assertEqual(self.client.get('/api/reports/mine/').data['features'][0]['id'], report.pk)
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_flag_appears_in_admin_and_review_removes_from_public_map(self):
        report = self.report()
        url = f'/api/reports/{report.pk}/flag/'
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(url, {'reason': 'Propio'}, format='json').status_code, 400)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post(url, {'reason': 'La ubicación es incorrecta'}, format='json').status_code, 201)
        self.assertEqual(self.client.post(url, {'reason': 'Repetido'}, format='json').status_code, 409)
        self.assertEqual(self.client.get('/api/management/stats/').status_code, 403)
        self.client.force_authenticate(self.admin)
        queue = self.client.get('/api/management/reports/')
        self.assertEqual(queue.data['results'][0]['id'], report.pk)
        stats = self.client.get('/api/management/stats/')
        self.assertEqual(stats.data['pending_reports'], 1)
        review = self.client.post(f'/api/management/reports/{report.pk}/review/', {'decision': 'remove'}, format='json')
        self.assertEqual(review.status_code, 200, review.data)
        self.assertIsNotNone(ReportFlag.objects.get(report=report).reviewed_at)
        self.assertEqual(self.client.get('/api/management/reports/').data['count'], 0)
        self.assertEqual(self.client.get(f'/api/reports/{report.pk}/').status_code, 404)

    def test_suspension_blocks_existing_jwt_and_termination_cannot_be_reactivated(self):
        token = self.client.post('/api/auth/login/', self.credentials, format='json').data['access']
        self.client.force_authenticate(self.admin)
        url = f'/api/management/users/{self.owner.pk}/'
        self.assertEqual(self.client.patch(url, {'status': 'suspended'}, format='json').status_code, 200)
        revoked = APIClient()
        revoked.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(revoked.get('/api/auth/me/').status_code, 401)
        self.assertEqual(self.client.patch(url, {'status': 'active'}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url, {'status': 'terminated'}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url, {'status': 'active'}, format='json').status_code, 400)

    def test_points_only_count_reports_verified_by_others(self):
        report = self.report()
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get('/api/auth/me/').data['points'], 0)
        self.client.force_authenticate(self.other)
        vote = self.client.post(f'/api/reports/{report.pk}/confirm/')
        self.assertEqual(vote.status_code, 200)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get('/api/auth/me/').data['points'], 7)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', PASSWORD_RESET_TIMEOUT=3600)
    def test_password_recovery_link_is_single_use(self):
        request = self.client.post('/api/auth/password/reset/', {'email': self.owner.email}, format='json')
        self.assertEqual(request.status_code, 200)
        link = mail.outbox[0].body.split()[-1]
        values = {k: v[0] for k, v in parse_qs(urlparse(link).query).items()}
        values['password'] = 'C0ntrasena-nueva-ubicacion'
        url = '/api/auth/password/reset/confirm/'
        self.assertEqual(self.client.post(url, values, format='json').status_code, 200)
        self.assertEqual(self.client.post(url, values, format='json').status_code, 400)
        login = self.client.post('/api/auth/login/', {'email': self.owner.email, 'password': values['password']}, format='json')
        self.assertEqual(login.status_code, 200)

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    def test_route_rankings_use_real_candidate_geometry_and_length_coverage(self, candidates):
        self.report()
        fast = [(-74.09, 4.61), (-74.08, 4.61), (-74.07, 4.61)]
        safer = [(-74.09, 4.61), (-74.08, 4.613), (-74.07, 4.61)]
        candidates.return_value = [
            {'coords': fast, 'distance_m': 2200, 'duration_s': 520},
            {'coords': safer, 'distance_m': 2400, 'duration_s': 610},
        ]
        Bikeway.objects.create(path=LineString(safer, srid=4326))
        self.client.force_authenticate(self.owner)
        result = self.client.post('/api/routes/search/', {
            'origin': {'lat': 4.61, 'lng': -74.09},
            'destination': {'lat': 4.61, 'lng': -74.07},
            'preference': 'bikeways',
        }, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        features = result.data['features']
        self.assertEqual(features[0]['properties']['kind'], 'bikeways')
        by_kind = {feature['properties']['kind']: feature for feature in features}
        self.assertEqual(by_kind['bikeways']['properties']['bikeway_pct'], 100)
        self.assertEqual(by_kind['fastest']['properties']['duration_s'], 528)
        self.assertEqual(by_kind['safest']['properties']['safety_index'], 100)
        self.assertLess(by_kind['fastest']['properties']['safety_index'], 100)
        selected = features[0]['id']
        trip = self.client.post('/api/trips/', {'route': selected}, format='json')
        self.assertEqual(trip.status_code, 201, trip.data)
        url = f"/api/trips/{trip.data['id']}/?include_route=1"
        detail = self.client.get(url)
        self.assertEqual(detail.data['route_detail']['id'], selected)
        self.assertEqual(detail.data['route_detail']['geometry'], features[0]['geometry'])
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(f'/api/routes/{selected}/').status_code, 404)
        self.assertEqual(self.client.get(f"/api/trips/{trip.data['id']}/").status_code, 404)

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    def test_secondary_route_remains_available_when_one_path_wins_all_criteria(self, candidates):
        candidates.return_value = [
            {'coords': [(-74.09, 4.61), (-74.07, 4.61)], 'distance_m': 2200, 'duration_s': 520},
            {'coords': [(-74.09, 4.61), (-74.08, 4.613), (-74.07, 4.61)], 'distance_m': 2400, 'duration_s': 610},
        ]
        self.client.force_authenticate(self.owner)
        response = self.client.post('/api/routes/search/', {
            'origin': {'lat': 4.61, 'lng': -74.09},
            'destination': {'lat': 4.61, 'lng': -74.07},
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        routes = response.data['features']
        self.assertEqual(routes[-1]['properties']['kind'], 'other')
        self.assertIsNone(routes[-1]['properties']['bikeway_pct'])

    def test_reports_warn_about_duplicates_and_limit_to_five_submissions(self):
        existing = self.report(self.other)
        self.client.force_authenticate(self.owner)
        payload = {
            'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [-74.08, 4.61]},
            'properties': {'type': 'pothole', 'severity': 'medium', 'description': 'Bache reciente'},
        }
        result = self.client.post('/api/reports/', payload, format='json')
        self.assertEqual(result.status_code, 409, result.data)
        self.assertEqual(result.data['duplicate']['id'], existing.pk)
        payload['allow_duplicate'] = True
        for _ in range(5):
            result = self.client.post('/api/reports/', payload, format='json')
            self.assertEqual(result.status_code, 201, result.data)
            self.client.delete(f"/api/reports/{result.data['id']}/")
        blocked = self.client.post('/api/reports/', payload, format='json')
        self.assertEqual(blocked.status_code, 429)
        self.assertGreater(int(blocked['Retry-After']), 0)

    def test_expired_reports_are_hidden_and_marked_by_maintenance(self):
        report = self.report()
        IncidentReport.objects.filter(pk=report.pk).update(created_at=timezone.now() - timedelta(days=61))
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get('/api/reports/').data['features'], [])
        call_command('maintain_reports', stdout=StringIO())
        report.refresh_from_db()
        self.assertEqual(report.state, IncidentReport.State.EXPIRED)

    def test_login_locks_and_logout_revokes_both_tokens(self):
        for _ in range(5):
            result = self.client.post('/api/auth/login/', {**self.credentials, 'password': 'incorrecta'}, format='json')
            self.assertEqual(result.status_code, 401)
        self.assertEqual(self.client.post('/api/auth/login/', self.credentials, format='json').status_code, 429)
        User.objects.filter(pk=self.owner.pk).update(locked_until=timezone.now() - timedelta(seconds=1))
        pair = self.client.post('/api/auth/login/', self.credentials, format='json').data
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + pair['access'])
        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)
        self.assertEqual(self.client.post('/api/auth/refresh/', {'refresh': pair['refresh']}, format='json').status_code, 401)

    def test_registration_consent_is_required(self):
        data = {'email': 'nueva@example.com', 'full_name': 'Persona Nueva', 'password': 'Bici-ruta-segura-2026'}
        self.assertEqual(self.client.post('/api/auth/register/', data, format='json').status_code, 400)
        data['privacy_accepted'] = True
        self.assertEqual(self.client.post('/api/auth/register/', data, format='json').status_code, 201)

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    def test_search_history_reroute_and_account_deletion(self, candidates):
        report = self.report()
        candidates.return_value = [{
            'coords': [(-74.09, 4.61), (-74.07, 4.61)], 'distance_m': 2200, 'duration_s': 600,
        }]
        self.client.force_authenticate(self.owner)
        query = {'origin': {'lat': 4.61, 'lng': -74.09}, 'destination': {'lat': 4.61, 'lng': -74.07},
                 'origin_label': 'Inicio de prueba', 'destination_label': 'Destino de prueba'}
        result = self.client.post('/api/routes/search/', query, format='json')
        selected = result.data['features'][0]['id']
        history = self.client.get('/api/routes/history/').data
        self.assertEqual(history[0]['route_ids'][0], selected)
        self.assertEqual(history[0]['origin_label'], query['origin_label'])
        trip = self.client.post('/api/trips/', {'route': selected}, format='json').data
        url = f"/api/trips/{trip['id']}/reroute/"
        result = self.client.post(url, {'route': selected, 'origin': query['origin']}, format='json')
        self.assertEqual(result.status_code, 204)
        candidates.return_value[0]['coords'] = [(-74.09, 4.62), (-74.07, 4.61)]
        result = self.client.post(url, {'route': selected, 'origin': {'lat': 4.62, 'lng': -74.09}}, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertNotEqual(result.data['trip']['route'], selected)
        self.assertEqual(result.data['trip']['id'], trip['id'])
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/routes/history/').data, [])
        self.assertEqual(self.client.post(url, {'route': selected, 'origin': query['origin']}, format='json').status_code, 404)
        self.client.force_authenticate(self.owner)
        password = self.credentials['password']
        self.assertEqual(self.client.delete('/api/auth/me/', {'current_password': password}, format='json').status_code, 400)
        self.assertEqual(self.client.delete('/api/auth/me/', {
            'confirm': True, 'current_password': password,
        }, format='json').status_code, 204)
        self.assertFalse(Route.objects.exists())
        self.assertFalse(Trip.objects.exists())
        self.assertFalse(RouteSearch.objects.exists())
        report.refresh_from_db()
        self.assertIsNone(report.author_id)

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    def test_favorites_are_private_and_saved_safety_reflects_report_changes(self, candidates):
        coords = [(-74.09, 4.61), (-74.08, 4.61), (-74.07, 4.61)]
        candidates.return_value = [{'coords': coords, 'distance_m': 2200, 'duration_s': 600}]
        self.client.force_authenticate(self.owner)
        response = self.client.post('/api/routes/search/', {
            'origin': {'lng': -74.09, 'lat': 4.61}, 'destination': {'lng': -74.07, 'lat': 4.61},
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        route = Route.objects.filter(created_by=self.owner).first()
        path = f'/api/routes/{route.pk}/'
        self.assertEqual(self.client.patch(path, {'is_favorite': True}, format='json').status_code, 200)
        self.assertEqual(self.client.get('/api/routes/favorites/').data[0]['id'], route.pk)
        self.assertEqual(self.client.get(path).data['properties']['safety_index'], 100)
        report = self.report()
        severe_score = self.client.get(path).data['properties']['safety_index']
        self.assertLess(severe_score, 100)
        updated = self.client.patch(f'/api/reports/{report.pk}/', {
            'type': 'Feature', 'properties': {'severity': 'low'},
        }, format='json')
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertGreater(self.client.get(path).data['properties']['safety_index'], severe_score)
        self.assertEqual(self.client.delete(f'/api/reports/{report.pk}/').status_code, 204)
        self.assertEqual(self.client.get(path).data['properties']['safety_index'], 100)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/routes/favorites/').data, [])
        self.assertEqual(self.client.patch(path, {'is_favorite': False}, format='json').status_code, 404)

    def test_routing_statistics_count_recorded_arrivals_and_only_accidents_in_hotspots(self):
        self.report()
        accident = self.report()
        accident.type = IncidentReport.Type.ACCIDENT
        accident.save(update_fields=['type'])
        points = [(-74.09, 4.61), (-74.07, 4.61)]
        route = Route.objects.create(created_by=self.owner, kind='fastest', distance_m=2200, duration_s=600,
                                     safety_index=100, origin=Point(*points[0], srid=4326),
                                     destination=Point(*points[1], srid=4326), path=LineString(points, srid=4326))
        self.client.force_authenticate(self.owner)
        started = self.client.post('/api/trips/', {'route': route.pk}, format='json')
        self.assertEqual(started.status_code, 201, started.data)
        Trip.objects.filter(pk=started.data['id']).update(resumed_at=timezone.now() - timedelta(minutes=11))
        finished = self.client.patch(f"/api/trips/{started.data['id']}/",
                                     {'status': 'finished', 'arrived_at_destination': True}, format='json')
        self.assertEqual(finished.status_code, 200, finished.data)
        self.client.force_authenticate(self.admin)
        stats = self.client.get('/api/management/stats/').data
        self.assertEqual(stats['routing_effectiveness']['arrival_pct'], 100)
        self.assertGreaterEqual(stats['routing_effectiveness']['mean_time_error_s'], 60)
        self.assertEqual(stats['hotspots'][0]['total'], 1)

    @patch('core.providers.BicycleRoutingAdapter.candidates')
    def test_three_recent_searches_keep_older_favorites_and_refresh_together(self, candidates):
        candidates.return_value = [{'coords': [(-74.09, 4.61), (-74.07, 4.61)],
                                    'distance_m': 2200, 'duration_s': 600}]
        self.client.force_authenticate(self.owner)
        query = {'origin': {'lat': 4.61, 'lng': -74.09}, 'destination': {'lat': 4.61, 'lng': -74.07}}
        for i in range(4):
            result = self.client.post('/api/routes/search/', {**query, 'origin_label': str(i)}, format='json')
            pk = result.data['features'][0]['id']
            self.client.post('/api/trips/', {'route': pk}, format='json')
            if i == 0:
                first = pk
                self.client.patch(f'/api/routes/{pk}/', {'is_favorite': True}, format='json')
        history = self.client.get('/api/routes/history/').data
        self.assertEqual([item['origin_label'] for item in history], ['3', '2', '1'])
        self.assertEqual(len(self.client.get('/api/trips/?recent=1').data), 3)
        self.assertEqual(len(self.client.get('/api/trips/').data), 4)
        self.assertEqual(self.client.get('/api/routes/favorites/').data[0]['id'], first)
        ids = history[0]['route_ids']
        params = {'ids': ','.join(map(str, ids))}
        with patch('core.services._score_paths', return_value=[(75, None)]) as score:
            choices = self.client.get('/api/routes/choices/', params).data['features']
            self.assertEqual([item['id'] for item in choices], ids)
            self.assertEqual(len(score.call_args.args[0]), 1)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/routes/choices/', params).status_code, 404)

    def test_polygon_import_keeps_previous_data_when_input_is_invalid(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / 'idugeo.json'
            polygon = Polygon.from_bbox((-74.09, 4.610, -74.08, 4.611))
            source.write_text(polygon.geojson, encoding='utf-8')
            with self.assertRaises(CommandError):
                call_command('load_bikeways', str(source), clear=True, stdout=StringIO())
            source.write_text('{"type":"Feature","properties":{},"geometry":' + polygon.geojson + '}', encoding='utf-8')
            call_command('load_bikeways', str(source), clear=True, stdout=StringIO())
            self.assertEqual(Bikeway.objects.get().path.geom_type, 'Polygon')
            source.write_text('{"type":"FeatureCollection","features":[]}', encoding='utf-8')
            with self.assertRaises(CommandError):
                call_command('load_bikeways', str(source), clear=True, stdout=StringIO())
            self.assertEqual(Bikeway.objects.count(), 1)

class GmailSetupTests(SimpleTestCase):
    @override_settings(DEBUG=True)
    @patch('bicisegura_api.gmail.use_local_mail', return_value=True)
    @patch('builtins.input', return_value='prueba@gmail.com')
    @patch('core.management.commands.configurar_gmail.getpass', return_value='abcd efgh ijkl mnop')
    @patch('bicisegura_api.gmail.save_account')
    @patch('smtplib.SMTP')
    @patch('smtplib.SMTP_SSL')
    def test_only_save_after_gmail_accepts_test(self, secure, smtp, save, *_):
        from smtplib import SMTPAuthenticationError, SMTPServerDisconnected

        client = secure.return_value
        client.login.side_effect = SMTPAuthenticationError(535, b'rejected')
        with self.assertRaises(CommandError):
            call_command('configurar_gmail', stdout=StringIO())
        save.assert_not_called()
        smtp.assert_not_called()
        client.login.side_effect = None
        call_command('configurar_gmail', stdout=StringIO())
        self.assertEqual(secure.call_args.args[:2], ('smtp.gmail.com', 465))
        save.assert_called_once_with('prueba@gmail.com', 'abcdefghijklmnop', 465)
        save.reset_mock()
        secure.side_effect = SMTPServerDisconnected('closed')
        call_command('configurar_gmail', stdout=StringIO(), stderr=StringIO())
        client = smtp.return_value
        self.assertEqual(smtp.call_args.args[:2], ('smtp.gmail.com', 587))
        self.assertTrue(client.starttls.called)
        self.assertEqual(client.sendmail.call_args.args[1], ['prueba@gmail.com'])
        save.assert_called_once_with('prueba@gmail.com', 'abcdefghijklmnop', 587)


class AddressLookupTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    @patch('core.providers.fetch_json')
    def test_bogota_address_uses_official_plate_and_normalizes_variants(self, fetch):
        fetch.return_value = {'features': [{
            'geometry': {'coordinates': [-74.03, 4.77]},
            'properties': {'PDONVIAL': 'CL 186', 'PDOTEXTO': '7 69'},
        }]}
        adapter = AddressSearchAdapter()
        result = adapter.suggestions('calle 186 7 - 69')
        self.assertEqual(result[0]['label'], 'Calle 186 # 7-69, Bogotá')
        self.assertEqual(result[0]['source'], 'district')
        self.assertEqual(adapter.suggestions('CL 186 # 7-69, Bogotá D.C.'), result)
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.args[1]['where'], "PDONVIAL = 'CL 186' AND PDOTEXTO IN ('7 69')")
        self.assertEqual(parse_bogota_address('Av Cra 9 # 123A-4'), ('AK 9', '123A', '4', ''))

    @patch('core.providers.fetch_json')
    def test_missing_plate_marks_photon_as_approximate_and_places_remain_available(self, fetch):
        photon = {'features': [{
            'geometry': {'coordinates': [-74.05, 4.6]},
            'properties': {'name': 'Lugar de prueba', 'countrycode': 'CO'},
        }]}
        fetch.side_effect = [{'features': []}, photon, photon]
        adapter = AddressSearchAdapter()
        approximate = adapter.suggestions('Carrera 2 # 22-33')
        self.assertTrue(approximate[0]['approximate'])
        self.assertEqual(approximate[0]['source'], 'photon')
        self.assertNotIn('approximate', adapter.suggestions('Lugar de prueba')[0])

    @patch('core.providers.fetch_json')
    def test_exact_plate_reuses_block_but_missing_plate_queries_district(self, fetch):
        fetch.return_value = {'features': [{
            'geometry': {'coordinates': [-74.03, 4.77]},
            'properties': {'PDONVIAL': 'CL 186', 'PDOTEXTO': '7 69'},
        }]}
        adapter = AddressSearchAdapter()
        block = adapter.suggestions('Calle 186 # 7')
        self.assertEqual(adapter.suggestions('CL 186 # 7-69'), block)
        fetch.assert_called_once()
        fetch.return_value['features'][0]['properties']['PDOTEXTO'] = '7 70'
        result = adapter.suggestions('Calle 186 # 7-70')
        self.assertIn('7-70', result[0]['label'])
        self.assertEqual(fetch.call_count, 2)

    def test_official_boundary_excludes_locations_inside_old_rectangle(self):
        self.assertTrue(inside_bogota(-74.08, 4.61))
        self.assertFalse(inside_bogota(-74.23, 4.71))
        self.assertFalse(inside_bogota(-74.10, 4.84))

    @override_settings(VALHALLA_ROUTE_URL='https://routing.example.test/route')
    @patch('core.providers.urlopen')
    def test_valhalla_costs_are_sent_and_full_geometry_is_decoded(self, request):
        import json
        from io import BytesIO

        # The two points use polyline6 and are 0.001 degrees apart.
        shape = '??o}@n}@'
        coords = list(_valhalla_shape(shape))
        self.assertEqual(coords, [(0, 0), (-0.001, 0.001)])
        route_reply = {'trip': {
            'legs': [{'shape': shape}],
            'summary': {'length': 0.15, 'time': 32},
        }}
        request.side_effect = [
            BytesIO(json.dumps(route_reply).encode()),
            BytesIO(json.dumps({'edges': [{'speed_limit': 30, 'road_class': 'residential',
                                           'unpaved': False}]}).encode()),
        ]
        routes = ValhallaBicycleAdapter(True, True, fitness='beginner').candidates((-74.1, 4.6), (-74.0, 4.6))
        route_request, trace_request = [call.args[0] for call in request.call_args_list]
        options = json.loads(route_request.data)['costing_options']['bicycle']
        self.assertEqual(options['use_roads'], 0)
        self.assertEqual(options['avoid_bad_surfaces'], 1)
        self.assertEqual(options['use_hills'], 0)
        self.assertTrue(trace_request.full_url.endswith('/trace_attributes'))
        self.assertEqual(routes[0]['coords'], tuple(coords))

        for edge in ({'speed_limit': 60, 'unpaved': False}, {'speed_limit': 30, 'unpaved': True}):
            cache.clear()
            request.side_effect = [
                BytesIO(json.dumps(route_reply).encode()),
                BytesIO(json.dumps({'edges': [edge]}).encode()),
            ]
            with self.assertRaises(NoMatchingCyclingRoute):
                ValhallaBicycleAdapter(True, True).candidates((-74.1, 4.6), (-74.0, 4.6))
