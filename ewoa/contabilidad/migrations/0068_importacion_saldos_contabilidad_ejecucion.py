from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0067_merge_20260910_0823"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ImportacionSaldosContabilidadEjecucion",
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
                ("cant_procesados", models.PositiveIntegerField(default=0)),
                ("cant_creados", models.PositiveIntegerField(default=0)),
                ("cant_con_error", models.PositiveIntegerField(default=0)),
                ("confirmo_descuadrado", models.BooleanField(default=False)),
                (
                    "bodega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="importaciones_saldos_contabilidad",
                        to="inventory.bodega",
                    ),
                ),
                (
                    "documento",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="importaciones_saldos",
                        to="contabilidad.documentoct",
                    ),
                ),
                (
                    "periodo",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="importaciones_saldos_contabilidad",
                        to="common.periodo",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="importaciones_saldos_contabilidad",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "importación saldos contables",
                "verbose_name_plural": "importaciones saldos contables",
                "db_table": "ctm_importacion_saldos_contabilidad_ejecucion",
                "ordering": ["-created_at"],
            },
        ),
    ]
