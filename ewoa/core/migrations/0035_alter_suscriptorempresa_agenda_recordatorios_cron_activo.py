from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_suscriptorempresa_agenda_recordatorios"),
    ]

    operations = [
        migrations.AlterField(
            model_name="suscriptorempresa",
            name="agenda_recordatorios_cron_activo",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text=(
                    "Espejo de catálogo (core_suscriptorempresa). "
                    "Cron enviar_recordatorios_agenda."
                ),
                verbose_name="recordatorios agenda cron activo",
            ),
        ),
    ]
