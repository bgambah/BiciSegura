from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0007_alter_bikeway_path'),
    ]

    operations = [
        migrations.AddField(
            model_name='incidentreport',
            name='verified_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='user',
            name='bicycle_type',
            field=models.CharField(blank=True, max_length=40),
        ),
        migrations.AddField(
            model_name='user',
            name='fitness_level',
            field=models.CharField(blank=True, choices=[('beginner', 'Principiante'), ('intermediate', 'Intermedia'), ('advanced', 'Avanzada')], max_length=12),
        ),
        migrations.AddField(
            model_name='user',
            name='route_preference',
            field=models.CharField(choices=[('safest', 'Más segura'), ('fastest', 'Más rápida'), ('bikeways', 'Más ciclorrutas')], default='safest', max_length=8),
        ),
    ]
