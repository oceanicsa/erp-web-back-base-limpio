# Generated manually — log auditoría orquestador retenciones

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0079_gasto_foto"),
    ]

    operations = [
        migrations.CreateModel(
            name="LogRetencionAplicada",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True,
                        db_index=True,
                        verbose_name="fecha ejecución",
                    ),
                ),
                (
                    "ejecucion_id",
                    models.UUIDField(
                        db_index=True,
                        help_text="Agrupa todos los logs de una corrida del orquestador.",
                        verbose_name="id ejecución",
                    ),
                ),
                (
                    "regla_ejecutada",
                    models.CharField(
                        db_index=True,
                        max_length=120,
                        verbose_name="regla ejecutada",
                    ),
                ),
                ("aplico", models.BooleanField(default=False, verbose_name="aplicó")),
                ("motivo", models.TextField(verbose_name="motivo")),
                (
                    "valor_calculado",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="valor calculado",
                    ),
                ),
                (
                    "valor_retefuente",
                    models.DecimalField(decimal_places=6, default=0, max_digits=20),
                ),
                (
                    "valor_reteica",
                    models.DecimalField(decimal_places=6, default=0, max_digits=20),
                ),
                (
                    "detalle",
                    models.JSONField(blank=True, default=dict, verbose_name="detalle"),
                ),
                (
                    "documento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="logs_retencion_aplicada",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
            ],
            options={
                "verbose_name": "log retención aplicada",
                "verbose_name_plural": "logs retención aplicada",
                "db_table": "inm_log_retencion_aplicada",
                "ordering": ["-created_at", "id"],
            },
        ),
        migrations.AddIndex(
            model_name="logretencionaplicada",
            index=models.Index(
                fields=["documento", "ejecucion_id"],
                name="inm_log_ret_doc_ejec_idx",
            ),
        ),
    ]
