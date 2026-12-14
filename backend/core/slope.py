"""RF-13: ajuste del tiempo por pendiente a partir de cotas muestreadas a lo largo del trazado."""
import math

from .rules import (
    ELEVATION_MAX_POINTS, ELEVATION_SAMPLE_M, MIN_CLIMB_SPEED_KMH, REFERENCE_SPEED_KMH,
    SLOPE_SLOWDOWN_PER_PCT, SLOPE_THRESHOLD_PCT,
)

_COS = math.cos(math.radians(4.65))  # latitud de Bogotá


def _metres(lng, lat):
    return (lng * 111320.0 * _COS, lat * 110540.0)


def sample_route(coords, step_m=ELEVATION_SAMPLE_M, max_points=ELEVATION_MAX_POINTS):
    """Puntos equidistantes sobre el trazado. Devuelve ([(lng, lat)], separación en metros)."""
    flat = [_metres(*c) for c in coords]
    lengths = [math.dist(a, b) for a, b in zip(flat, flat[1:])]
    total = sum(lengths)
    if len(coords) < 2 or total <= 0:
        return [], 0.0
    count = min(max_points, max(2, math.ceil(total / step_m) + 1))
    spacing = total / (count - 1)
    points, walked, index = [], 0.0, 0
    for k in range(count):
        target = k * spacing
        while index < len(lengths) - 1 and walked + lengths[index] < target:
            walked += lengths[index]
            index += 1
        t = 0.0 if lengths[index] == 0 else min(1.0, max(0.0, (target - walked) / lengths[index]))
        (x0, y0), (x1, y1) = coords[index], coords[index + 1]
        points.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return points, spacing


def smooth(values):
    """Media móvil de tres puntos: el modelo de elevación (~90 m) tiene ruido que inventaría pendientes."""
    if len(values) < 3:
        return list(values)
    inner = [(values[i - 1] + values[i] + values[i + 1]) / 3 for i in range(1, len(values) - 1)]
    return [values[0], *inner, values[-1]]


def climb_effect(elevations, spacing_m, speed_kmh=REFERENCE_SPEED_KMH):
    """(ascenso acumulado en m, segundos extra por tramos con pendiente > umbral).

    `speed_kmh` es la velocidad llana de quien pedalea (la de referencia o la de su perfil)."""
    if spacing_m <= 0 or len(elevations) < 2:
        return 0, 0
    heights = smooth(elevations)
    reference = speed_kmh / 3.6
    floor = min(MIN_CLIMB_SPEED_KMH, speed_kmh) / 3.6
    ascent = extra = 0.0
    for low, high in zip(heights, heights[1:]):
        rise = high - low
        if rise > 0:
            ascent += rise
        grade = 100 * rise / spacing_m
        if grade > SLOPE_THRESHOLD_PCT:
            speed = max(floor, reference * (1 - SLOPE_SLOWDOWN_PER_PCT * (grade - SLOPE_THRESHOLD_PCT)))
            extra += spacing_m / speed - spacing_m / reference
    return round(ascent), round(extra)
