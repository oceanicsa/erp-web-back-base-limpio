# Índice catálogo: empresas con conexiones pull/envío programadas

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0031_merge_20261026_1536"),
    ]

    operations = [
        migrations.AddField(
            model_name="suscriptorempresa",
            name="integraciones_conexiones_programadas_activo",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text=(
                    "Índice catálogo para job programado de conexiones "
                    "integraciones (pull/envío). Se actualiza desde el tenant."
                ),
                verbose_name="conexiones integraciones programadas activas",
            ),
        ),
    ]
