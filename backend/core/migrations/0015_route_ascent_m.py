from django.db import migrations, models


class Migration(migrations.Migration):
    """Ascenso acumulado de la ruta (RF-13). Idempotente por la misma razón que 0014."""

    dependencies = [
        ('core', '0014_user_privacy_policy_version'),
    ]

    operations = [
        migrations.RunSQL(
            sql='ALTER TABLE core_route ADD COLUMN IF NOT EXISTS ascent_m smallint NULL',
            reverse_sql='ALTER TABLE core_route DROP COLUMN IF EXISTS ascent_m',
            state_operations=[
                migrations.AddField(
                    model_name='route', name='ascent_m',
                    field=models.SmallIntegerField(default=None, null=True),
                ),
            ],
        ),
    ]
