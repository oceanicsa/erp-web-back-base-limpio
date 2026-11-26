from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        (
            "core",
            "0033_alter_suscriptorempresa_integraciones_conexiones_programadas_activo",
        ),
    ]

    operations = [
        migrations.AddField(
            model_name="suscriptorempresa",
            name="agenda_recordatorios_cron_activo",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text=(
                    "Espejo de catálogo (core_suscriptorempresa). "
                    "Cron recordatorios agenda."
                ),
                verbose_name="recordatorios agenda cron activo",
            ),
        ),
    ]
