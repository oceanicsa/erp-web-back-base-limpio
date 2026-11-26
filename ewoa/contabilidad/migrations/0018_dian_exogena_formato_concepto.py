import uuid
from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0001_initial"),
        ("contabilidad", "0017_cuenta_base_retencion_cuenta_unica"),
    ]

    operations = [
        migrations.CreateModel(
            name="DianExogenaFormato",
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
                    "formato",
                    models.PositiveIntegerField(
                        db_index=True,
                        unique=True,
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="formato",
                    ),
                ),
                (
                    "descripcion",
                    models.CharField(max_length=250, verbose_name="descripción"),
                ),
                (
                    "version",
                    models.PositiveIntegerField(
                        blank=True,
                        null=True,
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="versión",
                    ),
                ),
                (
                    "cuantia_minima_uvts",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        validators=[
                            django.core.validators.MinValueValidator(Decimal("0"))
                        ],
                        verbose_name="cuantía mínima UVTs",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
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
                "verbose_name": "formato exógena DIAN",
                "verbose_name_plural": "formatos exógena DIAN",
                "db_table": "ctp_dian_exogena_formato",
                "ordering": ["formato"],
                "indexes": [
                    models.Index(
                        fields=["descripcion"],
                        name="idx_ctp_dex_fmt_descripcion",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="DianExogenaConcepto",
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
                    "concepto",
                    models.PositiveIntegerField(
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="concepto",
                    ),
                ),
                (
                    "descripcion",
                    models.CharField(max_length=250, verbose_name="descripción"),
                ),
                (
                    "aplica_cuantia_minima",
                    models.BooleanField(
                        default=True,
                        verbose_name="aplica cuantía mínima",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado en"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "formato",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="conceptos",
                        to="contabilidad.dianexogenaformato",
                        verbose_name="formato",
                    ),
                ),
                (
                    "tercero_presentacion",
                    models.ForeignKey(
                        blank=True,
                        db_column="tercero_presentacion_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="dian_exogena_conceptos_presentacion",
                        to="common.tercero",
                        verbose_name="tercero presentación",
                    ),
                ),
            ],
            options={
                "verbose_name": "concepto exógena DIAN",
                "verbose_name_plural": "conceptos exógena DIAN",
                "db_table": "ctp_dian_exogena_concepto",
                "ordering": ["formato_id", "concepto"],
                "indexes": [
                    models.Index(
                        fields=["descripcion"],
                        name="idx_ctp_dex_con_descripcion",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="dianexogenaconcepto",
            constraint=models.UniqueConstraint(
                fields=("formato", "concepto"),
                name="uq_ctp_dian_exogena_concepto_formato_concepto",
            ),
        ),
    ]
