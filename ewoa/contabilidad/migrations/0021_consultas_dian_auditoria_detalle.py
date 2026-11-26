"""Auditoría Consultas DIAN — empresa, tiempo de respuesta."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0020_consultas_dian_auditoria"),
    ]

    operations = [
        migrations.AddField(
            model_name="consultasdianauditoria",
            name="empresa_id",
            field=models.PositiveIntegerField(
                blank=True,
                db_index=True,
                null=True,
                verbose_name="ID empresa",
            ),
        ),
        migrations.AddField(
            model_name="consultasdianauditoria",
            name="tiempo_respuesta_ms",
            field=models.PositiveIntegerField(
                blank=True,
                null=True,
                verbose_name="tiempo de respuesta (ms)",
            ),
        ),
    ]
