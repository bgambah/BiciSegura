import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import OuterRef, Subquery


def preserve_existing_confirmations(apps, schema_editor):
    reports = apps.get_model('core', 'IncidentReport')
    votes = apps.get_model('core', 'ReportVote')
    latest = votes.objects.filter(report_id=OuterRef('pk'), kind='confirm').order_by('-updated_at').values('updated_at')[:1]
    reports.objects.filter(confirmation_count__gt=0).update(last_confirmed_at=Subquery(latest))


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0009_alter_route_kind'),
    ]

    operations = [
        migrations.CreateModel(
            name='RevokedSession',
            fields=[
                ('key', models.CharField(max_length=32, primary_key=True, serialize=False)),
                ('expires_at', models.DateTimeField(db_index=True)),
            ],
        ),
        migrations.AddField(
            model_name='incidentreport',
            name='last_confirmed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(preserve_existing_confirmations, migrations.RunPython.noop),
        migrations.CreateModel(
            name='RouteSearch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('preference', models.CharField(max_length=8)),
                ('origin_label', models.CharField(blank=True, max_length=180)),
                ('destination_label', models.CharField(blank=True, max_length=180)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='route_searches', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddField(
            model_name='route',
            name='search',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='routes', to='core.routesearch'),
        ),
        migrations.CreateModel(
            name='ReportSubmission',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='report_submissions', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'indexes': [models.Index(fields=['user', 'created_at'], name='core_report_user_id_48c82e_idx')],
            },
        ),
    ]
