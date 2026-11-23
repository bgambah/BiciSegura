"""Planificación de rutas, cobertura de ciclorrutas y seguridad comunitaria."""
import math

from django.contrib.gis.gdal import CoordTransform, SpatialReference
from django.contrib.gis.geos import GeometryCollection, LineString, Point, Polygon

from .providers import BicycleRoutingAdapter
from .route_strategies import ROUTE_STRATEGIES
from .report_lifecycle import active_reports, decay
from .rules import (
    BIKEWAY_BONUS, CONFIRMATION_THRESHOLD, HALF_LIFE, INCIDENT_TYPE, INFLUENCE_M,
    REFERENCE_SPEED_KMH, SEVERITY, UNSAFE_THRESHOLD,
)
from django.utils import timezone

BIKEWAY_NEAR_M = 8     # tolerancia entre las geometrías del IDU y OpenStreetMap
ZONE_PENALTY = 10       # puntos que resta a una zona un incidente de peso 1
CELL_DEG = 0.005        # tamaño de celda de las zonas: unos 550 m

_COS = math.cos(math.radians(4.65))  # latitud de Bogotá, para pasar grados a metros


# --------------------------------------------------------------------------
# Geometría (en metros, con una proyección plana válida para una ciudad)
# --------------------------------------------------------------------------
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

    # The extra metre makes this broad-phase filter conservative, including
    # around curves discretized by GEOS. The coverage itself still uses 8 m.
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
    dx, dy = point.x - start[0], point.y - start[1]
    length2 = vx * vx + vy * vy
    offset = min(1, max(0, (dx * vx + dy * vy) / length2))
    return math.hypot(dx - offset * vx, dy - offset * vy)


def _safety_index(path, reports, coverage):
    """Índice de ruta ponderado por longitud de los tramos, sin contar giros como riesgo."""
    nearby = [(point, weight) for point, weight in reports if path.distance(point) <= INFLUENCE_M]
    if not nearby or not path.length:
        return 100
    weighted_score = 0.0
    worst = 100.0
    coords = path.coords
    for start, end in zip(coords, coords[1:]):
        length = math.dist(start, end)
        if not length:
            continue
        # Divide bordes largos para que un incidente no penalice todo un tramo recto de la cartografía.
        pieces = math.ceil(length / INFLUENCE_M)
        dx, dy = (end[0] - start[0]) / pieces, (end[1] - start[1]) / pieces
        for index in range(pieces):
            a = (start[0] + dx * index, start[1] + dy * index)
            b = (a[0] + dx, a[1] + dy)
            penalty = sum(weight for point, weight in nearby if _incident_spacing(point, a, b) <= INFLUENCE_M)
            bonus = 0
            if penalty and coverage is not None:
                bonus = BIKEWAY_BONUS * _bikeway_pct(LineString(a, b, srid=path.srid), coverage) / 100
            score = max(0, min(100, 100 - penalty + bonus))
            worst = min(worst, score)
            weighted_score += score * length / pieces
    # Un tramo peligroso sigue visible aunque el resto de la ruta sea largo.
    return round(0.7 * weighted_score / path.length + 0.3 * worst)


def _bikeway_pct(path, coverage):
    """Estima la proporción por longitud, sin contar dos veces las franjas superpuestas."""
    if coverage is None:
        return 0
    length = path.length
    return min(100, round(100 * path.intersection(coverage).length / length)) if length else 0


def plan_routes(origin, dest, provider=None):
    """Aplica cada estrategia a las rutas reales que devuelve el motor ciclista."""
    from .models import Bikeway, Route

    candidates = (provider or BicycleRoutingAdapter()).candidates(origin, dest)
    points = [point for candidate in candidates for point in candidate['coords']]
    lngs, lats = zip(*points)
    pad = 0.002  # incluye incidentes próximos y diferencias de alineación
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
    scored = [
        {
            **candidate,
            'safety_index': _safety_index(path, reports, coverage),
            'duration_s': max(candidate['duration_s'], round(candidate['distance_m'] / (REFERENCE_SPEED_KMH / 3.6))),
            'bikeway_pct': _bikeway_pct(path, coverage) if has_bikeways else None,
        }
        for candidate, path in zip(candidates, paths)
    ]
    winners = [(kind, min(scored, key=rank)) for kind, rank in ROUTE_STRATEGIES.items()]
    preferred_paths = {id(candidate) for _, candidate in winners}
    others = [(Route.Kind.OTHER, candidate) for candidate in scored if id(candidate) not in preferred_paths]
    return winners + others


def unsafe_zones(threshold=UNSAFE_THRESHOLD, reports=None, include_all=False):
    """GeoJSON con las celdas (~550 m) cuyo índice de seguridad es menor que `threshold`."""
    if reports is None:
        reports = _load_reports(recent_only=include_all)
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
