# Cabeceras libres y plantilla de cuerpo POST (acoplamiento API externa)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        (
            "integraciones",
            "0005_conexion_destino_pull_ejecucion",
        ),
    ]

    operations = [
        migrations.AddField(
            model_name="integracionconexiondestino",
            name="headers_extra",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="integracionconexiondestino",
            name="formato_cuerpo",
            field=models.CharField(
                blank=True,
                default="oceanic",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="integracionconexiondestino",
            name="plantilla_cuerpo",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
