# Programación ampliada (frecuencia, días, zona, alcance envío)

from __future__ import annotations

from django.db import migrations, models

import ewoa.integraciones.models.conexion


def _inferir_frecuencia_existente(apps, schema_editor):
    conexion = apps.get_model("integraciones", "IntegracionConexion")
    db_alias = schema_editor.connection.alias
    for fila in conexion.objects.using(db_alias).all().iterator():
        dias = int(fila.programacion_cada_dias or 1)
        if dias == 7:
            freq = "semanal"
        elif dias == 1:
            freq = "diario"
        else:
            freq = "intervalo"
        conexion.objects.using(db_alias).filter(pk=fila.pk).update(
            programacion_frecuencia=freq,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("integraciones", "0008_conexion_programacion"),
    ]

    operations = [
        migrations.AddField(
            model_name="integracionconexion",
            name="programacion_frecuencia",
            field=models.CharField(
                choices=[
                    ("diario", "Diario"),
                    ("semanal", "Semanal"),
                    ("intervalo", "Intervalo"),
                ],
                default="diario",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="integracionconexion",
            name="programacion_dias_semana",
            field=models.JSONField(
                blank=True,
                default=ewoa.integraciones.models.conexion.dias_semana_programacion_defecto,
            ),
        ),
        migrations.AddField(
            model_name="integracionconexion",
            name="programacion_zona_horaria",
            field=models.CharField(
                blank=True,
                default="America/Bogota",
                max_length=64,
            ),
        ),
        migrations.AddField(
            model_name="integracionconexion",
            name="envio_alcance",
            field=models.CharField(
                choices=[
                    ("cambios", "Cambios desde último envío"),
                    ("completo", "Catálogo completo"),
                ],
                default="cambios",
                max_length=16,
            ),
        ),
        migrations.RunPython(
            code=_inferir_frecuencia_existente,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
