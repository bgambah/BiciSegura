"""Parámetros de negocio del anexo del Workshop 1."""
from datetime import timedelta

SEVERITY = {'low': 1, 'medium': 3, 'high': 5}
INCIDENT_TYPE = {'theft': 5, 'harassment': 5, 'accident': 4, 'obstruction': 3,
                 'pothole': 2, 'flooding': 2, 'roadwork': 1, 'other': 1}
INFLUENCE_M = 100
BIKEWAY_BONUS = 15
CONFIRMATION_THRESHOLD = 3
HALF_LIFE = timedelta(days=14)
EXPIRATION = timedelta(days=60)
UNSAFE_THRESHOLD = 40
SOLVE_THRESHOLD = 3
REPORTS_PER_HOUR = 5
DUPLICATE_WINDOW = timedelta(hours=24)
DUPLICATE_RADIUS_M = 50
LOGIN_ATTEMPTS = 5
LOGIN_LOCK = timedelta(minutes=15)
DEVIATION_M = 50
REFERENCE_SPEED_KMH = 15
FAST_ROAD_KMH = 50

# RF-13: ajuste de tiempo por pendiente (anexo del Workshop 1: "reducción de velocidad en tramos > 5 %").
# La velocidad en subida baja SLOPE_SLOWDOWN_PER_PCT de la velocidad de referencia por cada punto
# porcentual de pendiente por encima del umbral, sin bajar de MIN_CLIMB_SPEED_KMH. En bajada no se acelera.
SLOPE_THRESHOLD_PCT = 5
SLOPE_SLOWDOWN_PER_PCT = 0.08
MIN_CLIMB_SPEED_KMH = 5
ELEVATION_SAMPLE_M = 120      # separación objetivo entre puntos de cota
ELEVATION_MAX_POINTS = 100    # máximo por solicitud al servicio de cotas
