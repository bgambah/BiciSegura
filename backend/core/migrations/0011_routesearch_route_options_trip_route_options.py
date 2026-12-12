from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0010_revokedsession_incidentreport_last_confirmed_at_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='routesearch',
            name='route_options',
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name='trip',
            name='route_options',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
