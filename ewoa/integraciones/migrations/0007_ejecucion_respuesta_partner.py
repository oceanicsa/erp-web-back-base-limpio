# Respuesta literal API externa + registro origen pull

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("integraciones", "0006_destino_headers_plantilla"),
    ]

    operations = [
        migrations.AddField(
            model_name="integracionejecucion",
            name="respuesta_partner",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="integracionejecucionitem",
            name="respuesta_partner",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="integracionejecucionitem",
            name="datos_origen",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
