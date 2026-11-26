"""Tabla ctp_consultas_dian_auditoria — consumo mensual Consultas DIAN."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0019_consultas_dian_config_nit_tercero"),
    ]

    operations = [
        migrations.CreateModel(
            name="ConsultasDianAuditoria",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "tipo_consulta",
                    models.CharField(
                        db_index=True,
                        max_length=32,
                        verbose_name="tipo de consulta",
                    ),
                ),
                (
                    "usuario_id",
                    models.PositiveIntegerField(
                        blank=True, null=True, verbose_name="ID usuario"
                    ),
                ),
                ("exito", models.BooleanField(default=True, verbose_name="éxito")),
                (
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, db_index=True, verbose_name="fecha"
                    ),
                ),
            ],
            options={
                "verbose_name": "auditoría consulta DIAN",
                "verbose_name_plural": "auditorías consultas DIAN",
                "db_table": "ctp_consultas_dian_auditoria",
            },
        ),
    ]
