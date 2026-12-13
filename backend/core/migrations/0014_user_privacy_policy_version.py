from django.db import migrations, models


class Migration(migrations.Migration):
    """Versión del aviso de privacidad aceptado (RNF-09).

    Idempotente (ADD COLUMN IF NOT EXISTS): una base que ya aplicó la versión anterior de este cambio, cuando se
    llamaba 0012_user_privacy_policy_version, no falla al volver a crear la columna.
    """

    dependencies = [
        ('core', '0013_default_favorite_for_older_clients'),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                "ALTER TABLE core_user ADD COLUMN IF NOT EXISTS privacy_policy_version varchar(20) NOT NULL DEFAULT ''",
                'ALTER TABLE core_user ALTER COLUMN privacy_policy_version DROP DEFAULT',
            ],
            reverse_sql='ALTER TABLE core_user DROP COLUMN IF EXISTS privacy_policy_version',
            state_operations=[
                migrations.AddField(
                    model_name='user', name='privacy_policy_version',
                    field=models.CharField(blank=True, max_length=20),
                ),
            ],
        ),
    ]
