from django.db import migrations, models


def copy_search_metadata(apps, schema_editor):
    Route = apps.get_model('core', 'Route')
    db_alias = schema_editor.connection.alias
    for route in Route.objects.using(db_alias).select_related('search').iterator():
        search = route.search
        if search is not None:
            route.origin_label = search.origin_label
            route.destination_label = search.destination_label
            route.route_options = search.route_options or {}
            route.save(update_fields=['origin_label', 'destination_label', 'route_options'], using=db_alias)


class Migration(migrations.Migration):
    dependencies = [('core', '0015_route_ascent_m')]

    operations = [
        migrations.AddField(model_name='route', name='origin_label', field=models.CharField(blank=True, max_length=180)),
        migrations.AddField(model_name='route', name='destination_label', field=models.CharField(blank=True, max_length=180)),
        migrations.AddField(model_name='route', name='route_options', field=models.JSONField(blank=True, default=dict)),
        migrations.RunPython(copy_search_metadata, migrations.RunPython.noop),
    ]
