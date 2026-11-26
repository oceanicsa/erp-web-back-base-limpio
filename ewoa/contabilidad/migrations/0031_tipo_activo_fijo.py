# Tipos de Activo Fijo — réplica tenant (HU-AF-01). Schema vacío; datos desde admin.

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0030_merge_20260710_1156"),
    ]

    operations = [
        migrations.CreateModel(
            name="TipoActivoFijo",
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
                    "uuid",
                    models.UUIDField(
                        db_index=True,
                        default=uuid.uuid4,
                        editable=False,
                        unique=True,
                        verbose_name="UUID de sincronización",
                    ),
                ),
                (
                    "descripcion",
                    models.CharField(
                        max_length=250,
                        unique=True,
                        verbose_name="descripción",
                    ),
                ),
                (
                    "vida_util",
                    models.PositiveSmallIntegerField(
                        help_text="Período de vida útil en meses.",
                        verbose_name="vida útil (meses)",
                    ),
                ),
                (
                    "coeficiente",
                    models.DecimalField(
                        decimal_places=4,
                        help_text="Tasa de depreciación anual (ej. 10.0000 = 10 %).",
                        max_digits=9,
                        verbose_name="coeficiente anual (%)",
                    ),
                ),
                (
                    "activo",
                    models.BooleanField(
                        db_index=True, default=True, verbose_name="activo"
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado en"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
            ],
            options={
                "verbose_name": "tipo de activo fijo",
                "verbose_name_plural": "tipos de activo fijo",
                "db_table": "ctm_tipo_activo_fijo",
                "ordering": ["descripcion"],
            },
        ),
    ]
