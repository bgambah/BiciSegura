
import math

from django.contrib.gis.gdal import CoordTransform, SpatialReference
from django.contrib.gis.geos import GeometryCollection, LineString, Point, Polygon

from .providers import BicycleRoutingAdapter, ElevationAdapter, MapServiceUnavailable
from .route_strategies import ROUTE_STRATEGIES
from .report_lifecycle import active_reports, decay
from .rules import (
    BIKEWAY_BONUS, CONFIRMATION_THRESHOLD, HALF_LIFE, INCIDENT_TYPE, INFLUENCE_M,
    REFERENCE_SPEED_KMH, SEVERITY, UNSAFE_THRESHOLD,
)
from django.utils import timezone

BIKEWAY_NEAR_M = 8     
ZONE_PENALTY = 10       
CELL_DEG = 0.005        

_COS = math.cos(math.radians(4.65)) 



def _proj(lng, lat):
    return (lng * 111320.0 * _COS, lat * 110540.0)


def _bbox_polygon(bbox):
    poly = Polygon.from_bbox(bbox)
    poly.srid = 4326
    return poly


def _load_reports(bbox=None, recent_only=False):
    now = timezone.now()
    qs = active_reports(now)
    if bbox:
        qs = qs.filter(location__within=_bbox_polygon(bbox))
    if recent_only:
        qs = qs.filter(created_at__gte=now - HALF_LIFE)
    return [
        (p.x, p.y, SEVERITY[severity] * INCIDENT_TYPE[kind] *
         (1.5 if count >= CONFIRMATION_THRESHOLD else 1) * decay(confirmed_at or created, now))
        for p, kind, severity, count, created, confirmed_at in qs.values_list(
            'location', 'type', 'severity', 'confirmation_count', 'created_at', 'last_confirmed_at',
        )
    ]


def _bikeway_coverage(bbox, paths, to_meters):
    from .models import Bikeway

   
    corridors = [path.buffer(BIKEWAY_NEAR_M + 1).prepared for path in paths]
    nearby = []
    geometries = Bikeway.objects.filter(path__intersects=_bbox_polygon(bbox)).values_list('path', flat=True)
    for geometry in geometries.iterator(chunk_size=500):
        geometry.transform(to_meters)
        if any(corridor.intersects(geometry) for corridor in corridors):
            nearby.append(geometry)
    return GeometryCollection(nearby, srid=3116).buffer(BIKEWAY_NEAR_M) if nearby else None


def route_distance_m(point, coords):
    return LineString([_proj(*coord) for coord in coords]).distance(Point(*_proj(*point)))


def _incident_spacing(point, start, end):
    vx, vy = end[0] - start[0], end[1] - start[1]
    dx, dy = point[0] - start[0], point[1] - start[1]
    length2 = vx * vx + vy * vy
    offset = min(1, max(0, (dx * vx + dy * vy) / length2))
    return math.hypot(dx - offset * vx, dy - offset * vy)


def _safety_index(path, reports, coverage):
    """Índice de ruta ponderado por longitud de los tramos, sin contar giros como riesgo."""
    nearby = [(point.coords, weight) for point, weight in reports if path.distance(point) <= INFLUENCE_M]
    if not nearby or not path.length:
        return 100
    weighted_score = 0.0
    worst = 100.0
    coords = path.coords
    for start, end in zip(coords, coords[1:]):
        length = math.dist(start, end)
        if not length:
            continue
        pieces = math.ceil(length / INFLUENCE_M)
        dx, dy = (end[0] - start[0]) / pieces, (end[1] - start[1]) / pieces
        for index in range(pieces):
            a = (start[0] + dx * index, start[1] + dy * index)
            b = (a[0] + dx, a[1] + dy)
            xmin, xmax = min(a[0], b[0]) - INFLUENCE_M, max(a[0], b[0]) + INFLUENCE_M
            ymin, ymax = min(a[1], b[1]) - INFLUENCE_M, max(a[1], b[1]) + INFLUENCE_M
            penalty = sum(weight for point, weight in nearby
                          if xmin <= point[0] <= xmax and ymin <= point[1] <= ymax
                          and _incident_spacing(point, a, b) <= INFLUENCE_M)
            bonus = 0
            if penalty and coverage is not None:
                bonus = BIKEWAY_BONUS * _bikeway_pct(LineString(a, b, srid=path.srid), coverage) / 100
            score = max(0, min(100, 100 - penalty + bonus))
            worst = min(worst, score)
            weighted_score += score * length / pieces
    # Un tramo peligroso sigue visible aunque el resto de la ruta sea largo.
    return round(0.7 * weighted_score / path.length + 0.3 * worst)


def _bikeway_pct(path, coverage):
    if coverage is None:
        return 0
    length = path.length
    return min(100, round(100 * path.intersection(coverage).length / length)) if length else 0


def _score_paths(candidates):
    from .models import Bikeway
    points = [point for candidate in candidates for point in candidate['coords']]
    lngs, lats = zip(*points)
    pad = 0.002  
    bbox = (min(lngs) - pad, min(lats) - pad, max(lngs) + pad, max(lats) + pad)
    reports = _load_reports(bbox)
    has_bikeways = Bikeway.objects.exists()
    paths = [LineString(candidate['coords'], srid=4326) for candidate in candidates]
    coverage = None
    if has_bikeways or reports:
        to_meters = CoordTransform(SpatialReference(4326), SpatialReference(3116))
        for path in paths:
            path.transform(to_meters)
        if has_bikeways:
            coverage = _bikeway_coverage(bbox, paths, to_meters)
        reports = [(Point(lng, lat, srid=4326).transform(to_meters, clone=True), weight)
                   for lng, lat, weight in reports]
    return [
        (_safety_index(path, reports, coverage), _bikeway_pct(path, coverage) if has_bikeways else None)
        for path in paths
    ]


def refresh_route_metrics(routes):
    grouped = {}
    for route in routes:
        grouped.setdefault(route.path.coords, []).append(route)
    if grouped:
        scores = _score_paths([{'coords': coords} for coords in grouped])
        for same_path, (safety, coverage) in zip(grouped.values(), scores):
            for route in same_path:
                route.safety_index = safety
                route.bikeway_pct = coverage
    return routes


def cycling_speed(user=None):
    if user is None:
        return REFERENCE_SPEED_KMH
    fitness_adjustment = {'beginner': -2, 'intermediate': 0, 'advanced': 3}
    bike_type = user.bicycle_type.casefold()
    bike_adjustment = {
        'ruta': 2, 'carretera': 2, 'road': 2, 'montaña': -1, 'montana': -1,
        'mtb': -1, 'eléctrica': 3, 'electrica': 3, 'plegable': -2,
    }
    adjustment = next((value for label, value in bike_adjustment.items() if label in bike_type), 0)
    return REFERENCE_SPEED_KMH + fitness_adjustment.get(user.fitness_level, 0) + adjustment


def _climbs(candidates, speed):
    """(ascenso, segundos extra) por alternativa; None si no hay servicio de cotas (se omite el ajuste)."""
    adapter = ElevationAdapter()
    if not adapter.enabled:
        return [None] * len(candidates)
    results = []
    for candidate in candidates:
        try:
            results.append(adapter.climb(candidate['coords'], speed))
        except MapServiceUnavailable:
            # Una alternativa sin cotas no debe descartar los resultados de las demás.
            results.append(None)
    return results


def plan_routes(origin, dest, provider=None, user=None):
    from .models import Route

    candidates = (provider or BicycleRoutingAdapter()).candidates(origin, dest)
    scores = _score_paths(candidates)
    speed = cycling_speed(user)
    climbs = _climbs(candidates, speed)
    scored = []
    for candidate, (safety, coverage), climb in zip(candidates, scores, climbs):
        route = {
            **candidate,
            'safety_index': safety,
            'bikeway_pct': coverage,
            # Tiempo: lo mayor entre el motor ajustado al perfil y la velocidad del ciclista, más el costo
            # de las subidas con pendiente > 5 % (RF-13).
            'duration_s': max(round(candidate['duration_s'] * REFERENCE_SPEED_KMH / speed),
                              round(candidate['distance_m'] / (speed / 3.6))) + (climb[1] if climb else 0),
            'ascent_m': climb[0] if climb else None,
        }
        scored.append(route)
    winners = [(kind, min(scored, key=rank)) for kind, rank in ROUTE_STRATEGIES.items()]
    preferred_paths = {id(candidate) for _, candidate in winners}
    others = [(Route.Kind.OTHER, candidate) for candidate in scored if id(candidate) not in preferred_paths]
    return winners + others


def unsafe_zones(threshold=UNSAFE_THRESHOLD, reports=None, include_all=False, bbox=None):
    """GeoJSON con las celdas (~550 m) cuyo índice de seguridad es menor que `threshold`."""
    if reports is None:
        if bbox:
            west, south, east, north = bbox
            bbox = (west - CELL_DEG, south - CELL_DEG, east + CELL_DEG, north + CELL_DEG)
        reports = _load_reports(bbox=bbox, recent_only=include_all)
    cells = {}
    for lng, lat, weight in reports:
        c = cells.setdefault((math.floor(lng / CELL_DEG), math.floor(lat / CELL_DEG)), [0.0, 0])
        c[0] += weight
        c[1] += 1
    features = []
    for (i, j), (weight, n) in cells.items():
        index = max(0, round(100 - weight * ZONE_PENALTY))
        if not include_all and index >= threshold:
            continue
        x0, y0 = round(i * CELL_DEG, 6), round(j * CELL_DEG, 6)
        x1, y1 = round(x0 + CELL_DEG, 6), round(y0 + CELL_DEG, 6)
        features.append({
            'type': 'Feature',
            'geometry': {'type': 'Polygon', 'coordinates': [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]},
            'properties': {'safety_index': index, 'reports': n},
        })
    return {'type': 'FeatureCollection', 'features': features}
