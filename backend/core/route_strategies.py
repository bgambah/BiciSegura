"""Strategy: independent ranking rules over the same set of viable bicycle paths."""


def safest(route):
    return (-route['safety_index'], route['duration_s'], route['distance_m'])


def fastest(route):
    return (route['duration_s'], route['distance_m'], -route['safety_index'])


def most_bikeways(route):
    return (-(route['bikeway_pct'] or 0), -route['safety_index'], route['duration_s'])


ROUTE_STRATEGIES = {'safest': safest, 'fastest': fastest, 'bikeways': most_bikeways}
