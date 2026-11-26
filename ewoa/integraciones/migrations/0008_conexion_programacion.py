# Programación de ejecución pull/envío (usuario define hora e intervalo)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("integraciones", "0007_ejecucion_respuesta_partner"),
    ]

    operations = [
        migrations.AddField(
            model_name="integracionconexion",
            name="programacion_habilitada",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="integracionconexion",
            name="programacion_hora",
            field=models.TimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="integracionconexion",
            name="programacion_cada_dias",
            field=models.PositiveSmallIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="integracionconexion",
            name="programacion_ultima_ejecucion",
            field=models.DateField(blank=True, null=True),
        ),
    ]
