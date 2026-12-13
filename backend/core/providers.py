
import logging
import math
import re
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from threading import local
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
import json

from django.conf import settings
from django.core.cache import cache

from .rules import FAST_ROAD_KMH

BOGOTA_BOUNDS = (-74.45, 3.73, -73.98, 4.84)
_boundary_cache = local()
logger = logging.getLogger(__name__)


class MapServiceUnavailable(Exception):
    pass


class NoCyclingRoute(Exception):
    pass


class NoMatchingCyclingRoute(NoCyclingRoute):
    pass


@lru_cache(maxsize=1)
def boundary_json():
    path = Path(__file__).with_name('data') / 'bogota_boundary.geojson'
    return json.dumps(json.loads(path.read_text(encoding='utf-8'))['geometry'])


def inside_bogota(lng, lat):
    from django.contrib.gis.geos import GEOSGeometry, Point

    west, south, east, north = BOGOTA_BOUNDS
    if not (west <= lng <= east and south <= lat <= north):
        return False
    if not hasattr(_boundary_cache, 'geometry'):
        _boundary_cache.geometry = GEOSGeometry(boundary_json(), srid=4326).prepared
    return _boundary_cache.geometry.covers(Point(lng, lat, srid=4326))


def fetch_json(url, params=None, timeout=10):
    if params:
        url += '?' + urlencode(params)
    req = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'BiciSegura/1.0'})
    with urlopen(req, timeout=timeout) as response:
        return json.load(response)


class BicycleRoutingAdapter:
    def candidates(self, origin, destination):
        points = ';'.join(f'{lng:.6f},{lat:.6f}' for lng, lat in (origin, destination))
        key = f'bicycle-routes:{points}'
        cached = cache.get(key)
        if cached is not None:
            return cached

        base_url = settings.BICYCLE_ROUTING_URL.rstrip('/')
        try:
            data = fetch_json(f'{base_url}/{points}', {
                'alternatives': 3, 'overview': 'full', 'geometries': 'geojson',
                'radiuses': '300;300', 'generate_hints': 'false',
            })
            if data.get('code') in ('NoRoute', 'NoSegment'):
                raise NoCyclingRoute
            if data.get('code') != 'Ok':
                raise ValueError('Unexpected routing response')
            routes = []
            seen = set()
            for candidate in data['routes']:
                coords = tuple((float(lng), float(lat)) for lng, lat in candidate['geometry']['coordinates'])
                distance, duration = float(candidate['distance']), float(candidate['duration'])
                if (len(coords) < 2 or len(set(coords)) < 2 or coords in seen
                        or not all(math.isfinite(x) for point in coords for x in point)
                        or not all(math.isfinite(v) and v > 0 for v in (distance, duration))):
                    continue
                seen.add(coords)
                routes.append({'coords': coords, 'distance_m': max(1, round(distance)),
                               'duration_s': max(1, round(duration))})
        except HTTPError as exc:
            if exc.code == 400:
                try:
                    code = json.load(exc).get('code')
                except (ValueError, AttributeError, OSError):
                    code = None
                if code in ('NoRoute', 'NoSegment'):
                    raise NoCyclingRoute from exc
            logger.warning('Bicycle routing HTTP error: %s', exc.code)
            raise MapServiceUnavailable from exc
        except (URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning('Bicycle routing service returned an error: %s', type(exc).__name__)
            raise MapServiceUnavailable from exc
        if not routes:
            raise NoCyclingRoute
        cache.set(key, routes, 600)
        return routes


ROAD_NAMES = {
    'AVENIDA CALLE': 'AC', 'AV CALLE': 'AC', 'AV CLL': 'AC', 'AC': 'AC',
    'AVENIDA CARRERA': 'AK', 'AV CARRERA': 'AK', 'AV CRA': 'AK', 'AK': 'AK',
    'CALLE': 'CL', 'CLL': 'CL', 'CL': 'CL',
    'CARRERA': 'KR', 'CARR': 'KR', 'CRA': 'KR', 'CR': 'KR', 'KR': 'KR',
    'DIAGONAL': 'DG', 'DIAG': 'DG', 'DG': 'DG',
    'TRANSVERSAL': 'TV', 'TRANS': 'TV', 'TV': 'TV',
}
ROAD_LABELS = {
    'AC': 'Avenida Calle', 'AK': 'Avenida Carrera', 'CL': 'Calle', 'KR': 'Carrera',
    'DG': 'Diagonal', 'TV': 'Transversal',
}
_ROAD_TYPES = '|'.join(ROAD_NAMES)
_LOCAL_ADDRESS = re.compile(
    rf'(?P<type>{_ROAD_TYPES})\s*(?P<road>\d{{1,4}}[A-Z]?(?: BIS(?: [A-Z](?= ))?)?(?: SUR| ESTE)?)'
    r'(?: +(?P<cross>\d{1,4}[A-Z]?(?: BIS)?)(?: +(?P<number>\d{1,4})(?P<area> SUR| ESTE)?)?)?'
)


def parse_bogota_address(query):
    query = re.sub(r'[, ]+BOGOT[ÁA](?:\s*,?\s*D\.?\s*C\.?)?$', '', query.upper()).strip()
    query = re.sub(r'[\s#.,–—-]+', ' ', query).strip()
    match = _LOCAL_ADDRESS.fullmatch(query)
    if not match:
        return None
    road_type, road, cross, number, area = match.groups()
    return f'{ROAD_NAMES[road_type]} {road}', cross, number, area or ''


class DistrictAddressAdapter:
    
    def suggestions(self, road, cross, number, area):
        
        # Reutilizar placas oficiales ya obtenidas al escribir el cruce.
        block_key = 'district-block:' + sha256(f'{road}|{cross}'.encode()).hexdigest()
        if number:
            plates = {f'{cross} {number}{area}', f'{cross} {number.zfill(2)}{area}'}
            block = cache.get(block_key)
            if block:
                found = [item for plate, item in block if plate in plates]
                if found:
                    return found[:6]
            clause = 'PDOTEXTO IN (' + ', '.join(f"'{plate}'" for plate in sorted(plates)) + ')'
        else:
            clause = f"PDOTEXTO LIKE '{cross} %'"
        where = f"PDONVIAL = '{road}' AND {clause}"
        key = 'district-address:' + sha256(where.encode()).hexdigest()
        cached = cache.get(key)
        if cached is not None:
            return cached
        try:
            data = fetch_json(settings.DISTRICT_ADDRESS_URL, {
                'where': where, 'outFields': 'PDONVIAL,PDOTEXTO',
                'outSR': 4326, 'resultRecordCount': 18, 'f': 'geojson',
            }, timeout=2)
            block = []
            seen = set()
            for feature in data['features']:
                lng, lat = feature['geometry']['coordinates'][:2]
                properties = feature['properties']
                street, plate = properties['PDONVIAL'], properties['PDOTEXTO']
                if not inside_bogota(lng, lat) or not plate or street != road:
                    continue
                marker = (round(lng, 5), round(lat, 5), plate)
                if marker in seen:
                    continue
                seen.add(marker)
                if (number and plate not in plates) or (not number and not plate.startswith(f'{cross} ')):
                    continue
                road_type, _, street_number = street.partition(' ')
                label = f'{ROAD_LABELS[road_type]} {street_number} # {cross}-{plate[len(cross) + 1:]}, Bogotá'
                block.append((plate, {'label': label, 'lat': lat, 'lng': lng, 'source': 'district'}))
        except (URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning('District address service returned an error: %s', type(exc).__name__)
            raise MapServiceUnavailable from exc
        if not number and block:
            cache.set(block_key, block, 3600)
        suggestions = [item for _, item in block[:6]]
        cache.set(key, suggestions, 3600 if suggestions else 90)
        return suggestions


class AddressSearchAdapter:
    
    def suggestions(self, query):
        address = parse_bogota_address(query)
        district_unavailable = False
        if address and address[1]:
            try:
                official = DistrictAddressAdapter().suggestions(*address)
                if official:
                    return official
            except MapServiceUnavailable:
                district_unavailable = True
        if address and address[2]:
            road, cross, number, area = address
            road_type, _, street_number = road.partition(' ')
            query = f'{ROAD_LABELS[road_type]} {street_number} #{cross}-{number}{area}'
        results = self._photon(query)
        if not results and district_unavailable:
            raise MapServiceUnavailable
        if address and address[2]:
            return [{**item, 'approximate': True} for item in results]
        return results

    def _photon(self, query):
        key = 'photon:' + sha256(query.casefold().encode()).hexdigest()
        cached = cache.get(key)
        if cached is not None:
            return cached
        try:
            data = fetch_json(settings.ADDRESS_SEARCH_URL, {
                'q': query, 'bbox': ','.join(map(str, BOGOTA_BOUNDS)),
                'lat': 4.65, 'lon': -74.09, 'limit': 6,
            }, timeout=2)
            suggestions = []
            seen = set()
            for feature in data['features']:
                lng, lat = feature['geometry']['coordinates'][:2]
                p = feature['properties']
                if not inside_bogota(lng, lat) or p.get('countrycode', 'CO') != 'CO':
                    continue
                street = ' '.join(filter(None, (p.get('street'), p.get('housenumber'))))
                parts = (p.get('name'), street, p.get('district'), p.get('city') or 'Bogotá')
                label = ', '.join(dict.fromkeys(filter(None, parts)))
                marker = (round(lng, 5), round(lat, 5), label)
                if marker not in seen:
                    seen.add(marker)
                    suggestions.append({'label': label, 'lat': lat, 'lng': lng, 'source': 'photon'})
        except (URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning('Address search service returned an error: %s', type(exc).__name__)
            raise MapServiceUnavailable from exc
        cache.set(key, suggestions, 300)
        return suggestions

class ElevationAdapter:
    """Cotas (m s. n. m.) de un servicio con el formato de Open-Meteo; ver ELEVATION_API_URL."""
    DOWN_KEY = 'elevation-down'

    @property
    def enabled(self):
        return bool(settings.ELEVATION_API_URL)

    def profile(self, points):
        """Cotas de hasta 100 puntos (lng, lat). Falla rápido si el servicio acaba de fallar."""
        if cache.get(self.DOWN_KEY):
            raise MapServiceUnavailable
        key = 'elevation:' + sha256(repr([(round(x, 5), round(y, 5)) for x, y in points]).encode()).hexdigest()
        cached = cache.get(key)
        if cached is not None:
            return cached
        try:
            data = fetch_json(settings.ELEVATION_API_URL, {
                'latitude': ','.join(f'{lat:.5f}' for _, lat in points),
                'longitude': ','.join(f'{lng:.5f}' for lng, _ in points),
            }, timeout=3)
            values = [float(v) for v in data['elevation']]
            if len(values) != len(points) or not all(math.isfinite(v) for v in values):
                raise ValueError('Respuesta de cotas incompleta')
        except (URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning('Elevation service returned an error: %s', type(exc).__name__)
            cache.set(self.DOWN_KEY, True, 60)  # no reintentar en cada búsqueda durante un minuto
            raise MapServiceUnavailable from exc
        cache.set(key, values, 86400)  # el relieve no cambia
        return values

    def climb(self, coords, speed_kmh=None):
        """(ascenso m, segundos extra por pendiente) de un trazado, o MapServiceUnavailable."""
        from .rules import REFERENCE_SPEED_KMH
        from .slope import climb_effect, sample_route

        points, spacing = sample_route(coords)
        if not points:
            return 0, 0
        return climb_effect(self.profile(points), spacing, speed_kmh or REFERENCE_SPEED_KMH)


def _valhalla_shape(encoded):
    
    values = iter(encoded)
    lat = lng = 0
    while (char := next(values, None)) is not None:
        deltas = []
        for first in (char, None):
            result = shift = 0
            current = first if first is not None else next(values)
            while True:
                digit = ord(current) - 63
                if not 0 <= digit <= 63 or shift > 30:
                    raise ValueError('Invalid polyline')
                result |= (digit & 31) << shift
                if digit < 32:
                    break
                shift += 5
                current = next(values)
            deltas.append(-(result // 2) - 1 if result & 1 else result // 2)
        lat += deltas[0]
        lng += deltas[1]
        yield lng / 1_000_000, lat / 1_000_000


class ValhallaBicycleAdapter:
    def __init__(self, avoid_fast_roads, avoid_unpaved, bicycle_type='', fitness=''):
        self.avoid_fast_roads = avoid_fast_roads
        self.avoid_unpaved = avoid_unpaved
        self.options = {}
        types = {'ruta': 'Road', 'carretera': 'Road', 'montaña': 'Mountain', 'montana': 'Mountain',
                 'mtb': 'Mountain', 'híbrida': 'Hybrid', 'hibrida': 'Hybrid', 'gravel': 'Cross'}
        normalized = bicycle_type.casefold()
        kind = next((value for label, value in types.items() if label in normalized), None)
        if kind:
            self.options['bicycle_type'] = kind
        if fitness in ('beginner', 'intermediate', 'advanced'):
            self.options['use_hills'] = {'beginner': 0, 'intermediate': 0.25, 'advanced': 0.6}[fitness]
        if avoid_fast_roads:
            self.options['use_roads'] = 0
        if avoid_unpaved:
            self.options.update(bicycle_type='Road', avoid_bad_surfaces=1)

    def matches_preferences(self, candidate, url):
        if not (self.avoid_fast_roads or self.avoid_unpaved):
            return True
        attributes = {'edge.use', 'edge.road_class', 'edge.speed_limit', 'edge.speed',
                      'edge.unpaved', 'edge.surface'}
        endpoint = urlsplit(url)
        trace_url = endpoint._replace(path=endpoint.path.rstrip('/').rsplit('/', 1)[0] + '/trace_attributes').geturl()
        for leg in candidate['legs']:
            payload = {
                'encoded_polyline': leg['shape'], 'shape_match': 'edge_walk', 'costing': 'bicycle',
                'costing_options': {'bicycle': self.options}, 'units': 'kilometers',
                'filters': {'action': 'include', 'attributes': sorted(attributes)},
            }
            request = Request(trace_url, data=json.dumps(payload).encode(), headers={
                'Content-Type': 'application/json', 'User-Agent': 'BiciSegura/1.0',
            })
            with urlopen(request, timeout=6) as response:
                edges = json.load(response)['edges']
            if not edges or any(not self.accepts_edge(edge) for edge in edges):
                return False
        return True

    def accepts_edge(self, edge):
        if self.avoid_unpaved:
            surface = edge.get('surface')
            if edge.get('unpaved') is True:
                return False
            paved_surfaces = ('paved_smooth', 'paved', 'paved_rough')
            if surface not in paved_surfaces and (surface is not None or edge.get('unpaved') is not False):
                return False
        if self.avoid_fast_roads and edge.get('use') != 'cycleway':
            speed = edge.get('speed_limit') or edge.get('speed')
            if (edge.get('road_class') in ('motorway', 'trunk')
                    or not isinstance(speed, (int, float)) or not 0 < speed <= FAST_ROAD_KMH):
                return False
        return True

    def candidates(self, origin, destination):
        url = settings.VALHALLA_ROUTE_URL
        payload = {
            'locations': [{'lon': lng, 'lat': lat, 'radius': 300} for lng, lat in (origin, destination)],
            'costing': 'bicycle', 'costing_options': {'bicycle': self.options},
            'alternates': 2, 'units': 'kilometers', 'shape_format': 'polyline6',
        }
        body = json.dumps(payload, separators=(',', ':')).encode()
        key = f'valhalla-routes:{self.avoid_fast_roads}:{self.avoid_unpaved}:' + sha256(url.encode() + body).hexdigest()
        cached = cache.get(key)
        if cached is not None:
            return cached
        try:
            req = Request(url, data=body, headers={
                'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'BiciSegura/1.0',
            })
            with urlopen(req, timeout=10) as response:
                data = json.load(response)
            trips = [data['trip'], *(item['trip'] for item in data.get('alternates', []))]
            candidates = []
            seen = set()
            for trip in trips:
                points = []
                for leg in trip['legs']:
                    leg_points = list(_valhalla_shape(leg['shape']))
                    points.extend(leg_points[1:] if points and leg_points and points[-1] == leg_points[0] else leg_points)
                coords = tuple(points)
                distance, duration = trip['summary']['length'] * 1000, trip['summary']['time']
                if (len(set(coords)) >= 2 and coords not in seen
                        and all(math.isfinite(v) and v > 0 for v in (distance, duration))):
                    seen.add(coords)
                    if not self.matches_preferences(trip, url):
                        continue
                    candidates.append({'coords': coords, 'distance_m': round(distance), 'duration_s': round(duration)})
        except HTTPError as exc:
            try:
                code = json.load(exc).get('error_code')
            except (OSError, TypeError, AttributeError, ValueError):
                code = None
            if code in (170, 171, 442):
                raise NoCyclingRoute from exc
            raise MapServiceUnavailable from exc
        except (URLError, OSError, KeyError, TypeError, ValueError, AttributeError, RuntimeError) as exc:
            logger.warning('Valhalla routing returned an error: %s', type(exc).__name__)
            raise MapServiceUnavailable from exc
        if not candidates:
            if self.avoid_fast_roads or self.avoid_unpaved:
                raise NoMatchingCyclingRoute
            raise NoCyclingRoute
        cache.set(key, candidates, 600)
        return candidates
