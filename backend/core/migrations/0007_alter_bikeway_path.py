import django.contrib.gis.db.models.fields
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0006_alter_route_bikeway_pct_reportflag'),
    ]

    operations = [
        migrations.AlterField(
            model_name='bikeway',
            name='path',
            field=django.contrib.gis.db.models.fields.GeometryField(srid=4326),
        ),
    ]
