"""Adapters for the public map services used by BiciSegura."""
import logging
import math
import re
from hashlib import sha256
from pathlib import Path
from threading import local
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import json

from django.conf import settings
from django.core.cache import cache

BOGOTA_BOUNDS = (-74.45, 3.73, -73.98, 4.84)
_boundary_cache = local()
logger = logging.getLogger(__name__)


class MapServiceUnavailable(Exception):
    pass


class NoCyclingRoute(Exception):
    pass


def inside_bogota(lng, lat):
    from django.contrib.gis.geos import GEOSGeometry, Point

    west, south, east, north = BOGOTA_BOUNDS
    if not (west <= lng <= east and south <= lat <= north):
        return False
    if not hasattr(_boundary_cache, 'geometry'):
        path = Path(__file__).with_name('data') / 'bogota_boundary.geojson'
        feature = json.loads(path.read_text(encoding='utf-8'))
        _boundary_cache.geometry = GEOSGeometry(json.dumps(feature['geometry']), srid=4326).prepared
    return _boundary_cache.geometry.covers(Point(lng, lat, srid=4326))


def fetch_json(url, params=None, timeout=10):
    if params:
        url += '?' + urlencode(params)
    req = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'BiciSegura/1.0'})
    with urlopen(req, timeout=timeout) as response:
        return json.load(response)


class BicycleRoutingAdapter:
    """Translate OSRM's bicycle-network response into route candidates."""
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
    """Resolve official point addresses by street (PDONVIAL) and plate (PDOTEXTO)."""
    def suggestions(self, road, cross, number, area):
        # These values come only from the strict address parser.
        if number:
            # Plate numbers below ten are usually zero-padded in the source.
            plates = {f'{cross} {number}{area}', f'{cross} {number.zfill(2)}{area}'}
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
            }, timeout=3)
            suggestions = []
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
                suggestions.append({'label': label, 'lat': lat, 'lng': lng, 'source': 'district'})
        except (URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning('District address service returned an error: %s', type(exc).__name__)
            raise MapServiceUnavailable from exc
        suggestions = suggestions[:6]
        cache.set(key, suggestions, 3600 if suggestions else 90)
        return suggestions


class AddressSearchAdapter:
    """Use Catastro for structured addresses and Photon for places and fallback."""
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
            }, timeout=3)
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

def _valhalla_shape(encoded):
    """Decode each leg's polyline6 to the same lng/lat order as OSRM."""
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
    def __init__(self, avoid_fast_roads, avoid_unpaved):
        self.options = {}
        if avoid_fast_roads:
            self.options['use_roads'] = 0
        if avoid_unpaved:
            self.options.update(bicycle_type='Road', avoid_bad_surfaces=1)

    def candidates(self, origin, destination):
        url = settings.VALHALLA_ROUTE_URL
        payload = {
            'locations': [{'lon': lng, 'lat': lat, 'radius': 300} for lng, lat in (origin, destination)],
            'costing': 'bicycle', 'costing_options': {'bicycle': self.options},
            'alternates': 2, 'units': 'kilometers', 'shape_format': 'polyline6',
        }
        body = json.dumps(payload, separators=(',', ':')).encode()
        key = 'valhalla-routes:' + sha256(url.encode() + body).hexdigest()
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
            raise NoCyclingRoute
        cache.set(key, candidates, 600)
        return candidates
