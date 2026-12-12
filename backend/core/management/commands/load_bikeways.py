import json
from collections import Counter
from urllib.error import URLError

from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, WKBWriter
from django.contrib.gis.geos.error import GEOSException
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Bikeway
from core.providers import fetch_json

NAME_KEYS = ('name', 'nombre', 'NOMBRE', 'Name', 'NOM_CICLO', 'nom_via')
BOGOTA_SOURCE = (
    'https://serviciosgis.catastrobogota.gov.co/arcgis/rest/services/'
    'Mapa_Referencia/Mapa_Referencia/MapServer/18/query'
)
GEOMETRY_TYPES = {'LineString', 'MultiLineString', 'Polygon', 'MultiPolygon'}


def official_features():
    params = {'where': '1=1'}
    count = fetch_json(BOGOTA_SOURCE, {**params, 'returnCountOnly': 'true', 'f': 'json'}, timeout=25)['count']
    if not isinstance(count, int) or count < 1:
        raise ValueError('El servicio oficial no devolvió registros.')
    features = []
    for offset in range(0, count, 1000):
        page = fetch_json(BOGOTA_SOURCE, {
            **params, 'outFields': 'OBJECTID,CICCODIGO', 'outSR': 4326,
            'geometryPrecision': 7, 'orderByFields': 'OBJECTID',
            'resultOffset': offset, 'resultRecordCount': 1000, 'f': 'geojson',
        }, timeout=45)
        features.extend(page['features'])
    ids = {feature['properties']['OBJECTID'] for feature in features}
    if len(features) != count or len(ids) != count:
        raise ValueError('La red oficial cambió durante la descarga o se recibió incompleta. Reintenta.')
    return features


class Command(BaseCommand):
    help = 'Carga el GeoJSON de ciclorrutas o descarga la red oficial de Bogotá desde el servicio del IDU.'

    def add_arguments(self, parser):
        parser.add_argument('--if-empty', action='store_true', help='Conserva una red ya importada.')
        parser.add_argument('archivo', nargs='?', help='Ruta de un archivo GeoJSON.')
        parser.add_argument('--bogota', action='store_true', help='Importa la fuente oficial y reemplaza la red anterior.')
        parser.add_argument('--srid', type=int, default=4326, help='EPSG de entrada, por defecto 4326.')
        parser.add_argument('--clear', action='store_true', help='Reemplaza las ciclorrutas existentes tras validar los datos.')

    def handle(self, *args, **opts):
        if bool(opts['archivo']) == opts['bogota']:
            raise CommandError('Indica un archivo GeoJSON o usa --bogota.')
        if opts['if_empty'] and Bikeway.objects.exists():
            self.stdout.write('Ya hay ciclorrutas. Se conservan los datos existentes.')
            return
        try:
            if opts['bogota']:
                features = official_features()
            else:
                with open(opts['archivo'], encoding='utf-8-sig') as file:
                    data = json.load(file)
                features = data.get('features', [data] if data.get('type') == 'Feature' else [])
        except (URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise CommandError(f'No se pudo obtener la red de ciclorrutas: {exc}') from exc

        srid = 4326 if opts['bogota'] else opts['srid']
        bikeways = []
        types = Counter()
        for feature in features:
            geom = feature.get('geometry') or {}
            if geom.get('type') not in GEOMETRY_TYPES:
                raise CommandError('El GeoJSON contiene un registro sin geometría de ciclorruta válida.')
            try:
                path = GEOSGeometry(json.dumps(geom))
                path.srid = srid
                if path.hasz:
                    path = GEOSGeometry(WKBWriter(dim=2).write(path), srid=srid)
                if srid != 4326:
                    path.transform(4326)
                if not path.valid:
                    path = path.make_valid()
                    if path.geom_type == 'GeometryCollection' and geom['type'] in ('Polygon', 'MultiPolygon'):
                        polygons = []
                        for part in path:
                            if part.geom_type == 'Polygon':
                                polygons.append(part)
                            elif part.geom_type == 'MultiPolygon':
                                polygons.extend(part)
                        path = MultiPolygon(polygons, srid=4326)
                if path.empty or path.geom_type not in GEOMETRY_TYPES:
                    raise ValueError('Geometría vacía o no compatible')
            except (GEOSException, ValueError, TypeError) as exc:
                raise CommandError(f'Geometría inválida en el registro {feature.get("id", "?")}: {exc}') from exc
            props = feature.get('properties') or {}
            name = next((str(props[key]) for key in NAME_KEYS if props.get(key)), '')[:150]
            bikeways.append(Bikeway(name=name, path=path))
            types[path.geom_type] += 1
        if not bikeways:
            raise CommandError('No se encontraron geometrías de ciclorruta para cargar.')

        with transaction.atomic():
            if opts['if_empty'] and Bikeway.objects.exists():
                return
            if opts['clear'] or opts['bogota']:
                Bikeway.objects.all().delete()
            Bikeway.objects.bulk_create(bikeways, batch_size=500)
        self.stdout.write(self.style.SUCCESS(f'{len(bikeways)} tramos cargados ({dict(types)}).'))
