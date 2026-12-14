from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0008_incidentreport_verified_at_user_bicycle_type_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='route',
            name='kind',
            field=models.CharField(choices=[('safest', 'Más segura'), ('fastest', 'Más rápida'), ('bikeways', 'Más ciclorrutas'), ('other', 'Alternativa')], max_length=8),
        ),
    ]
