import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("contabilidad", "0018_cierre_contable"),
    ]

    operations = [
        migrations.CreateModel(
            name="CierreContableGeneracion",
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("anio", models.PositiveIntegerField(verbose_name="año")),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("PENDIENTE", "Pendiente"),
                            ("EN_EJECUCION", "En ejecución"),
                            ("COMPLETADO", "Completado"),
                            ("ERROR", "Error"),
                        ],
                        default="PENDIENTE",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                (
                    "error_codigo",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=20,
                        verbose_name="código de error",
                    ),
                ),
                (
                    "error_mensaje",
                    models.TextField(
                        blank=True,
                        default="",
                        verbose_name="mensaje de error",
                    ),
                ),
                (
                    "procesado_at",
                    models.DateTimeField(
                        blank=True,
                        null=True,
                        verbose_name="procesado en",
                    ),
                ),
                (
                    "cierre_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="generaciones",
                        to="contabilidad.cierrecontable",
                        verbose_name="cierre contable",
                    ),
                ),
                (
                    "documento_ct",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="generaciones_cierre_contable",
                        to="contabilidad.documentoct",
                        verbose_name="documento contable",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="generaciones_cierre_contable",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "generación cierre contable",
                "verbose_name_plural": "generaciones cierres contables",
                "db_table": "ctp_cierre_contable_generacion",
                "ordering": ["-created_at", "-id"],
                "indexes": [
                    models.Index(
                        fields=["cierre_contable", "anio", "estado"],
                        name="idx_ctp_cierre_gen_cierre_anio",
                    )
                ],
            },
        ),
    ]
