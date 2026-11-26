# Generated manually for async import jobs

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0116_merge_20261001_0946"),
    ]

    operations = [
        migrations.CreateModel(
            name="ImportarMovimientosFacturacionJob",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("usuario_id", models.PositiveIntegerField(verbose_name="usuario")),
                (
                    "tipo_documento_id",
                    models.PositiveIntegerField(verbose_name="tipo de documento"),
                ),
                (
                    "archivo",
                    models.FileField(
                        max_length=500,
                        upload_to="import_movimientos_facturacion/%Y/%m/",
                    ),
                ),
                (
                    "nombre_archivo_original",
                    models.CharField(blank=True, max_length=255),
                ),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("pendiente", "Pendiente"),
                            ("procesando", "Procesando"),
                            ("completado", "Completado"),
                            ("error", "Error"),
                        ],
                        default="pendiente",
                        max_length=20,
                    ),
                ),
                ("resultado", models.JSONField(blank=True, null=True)),
                ("mensaje_error", models.TextField(blank=True, default="")),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("finalizado_en", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "db_table": "inp_importar_movimientos_facturacion_job",
                "ordering": ("-creado_en",),
            },
        ),
        migrations.AddIndex(
            model_name="importarmovimientosfacturacionjob",
            index=models.Index(
                fields=["usuario_id", "estado"],
                name="inp_imp_mov_job_us_est_idx",
            ),
        ),
    ]
