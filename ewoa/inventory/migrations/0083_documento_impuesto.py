# Generated manually — detalle RF/RI por documento.

from decimal import Decimal

import django.db.models.deletion
from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0082_log_retencion_verbose_names"),
        ("contabilidad", "0052_config_rete_ica_cuentas_globales"),
    ]

    operations = [
        migrations.CreateModel(
            name="DocumentoImpuesto",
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
                    models.DateTimeField(auto_now_add=True, verbose_name="creado en"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "tipo",
                    models.CharField(
                        choices=[
                            ("retefuente", "Retención en la fuente"),
                            ("reteica", "Retención ICA"),
                        ],
                        db_index=True,
                        max_length=20,
                        verbose_name="tipo",
                    ),
                ),
                (
                    "base",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=20,
                        validators=[MinValueValidator(Decimal("0"))],
                        verbose_name="base",
                    ),
                ),
                (
                    "porcentaje",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        help_text="Tarifa aplicada (p. ej. 2.500000 = 2.5%).",
                        max_digits=10,
                        validators=[MinValueValidator(Decimal("0"))],
                        verbose_name="porcentaje",
                    ),
                ),
                (
                    "valor",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=20,
                        validators=[MinValueValidator(Decimal("0"))],
                        verbose_name="valor",
                    ),
                ),
                (
                    "origen",
                    models.CharField(
                        choices=[
                            ("grupo", "Grupo de producto"),
                            ("gasto", "Gasto"),
                            ("empresa", "Configuración empresa (ICA global)"),
                            ("manual", "Captura manual"),
                            ("orquestador", "Cálculo automático"),
                        ],
                        default="orquestador",
                        max_length=20,
                        verbose_name="origen",
                    ),
                ),
                (
                    "es_declarante",
                    models.BooleanField(
                        default=False,
                        verbose_name="tercero declarante al calcular",
                    ),
                ),
                (
                    "concepto_retencion",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="documento_impuestos",
                        to="contabilidad.conceptoretencion",
                        verbose_name="concepto de retención",
                    ),
                ),
                (
                    "documento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="impuestos_retencion",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
                (
                    "gasto",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="documento_impuestos",
                        to="inventory.gasto",
                        verbose_name="gasto",
                    ),
                ),
                (
                    "grupo",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="documento_impuestos",
                        to="inventory.grupo",
                        verbose_name="grupo de producto",
                    ),
                ),
            ],
            options={
                "verbose_name": "impuesto / retención de documento",
                "verbose_name_plural": "impuestos / retenciones de documento",
                "db_table": "inm_documento_impuesto",
                "ordering": ["documento_id", "tipo", "id"],
                "indexes": [
                    models.Index(
                        fields=["documento", "tipo"],
                        name="inm_doc_imp_doc_tipo_idx",
                    ),
                ],
            },
        ),
    ]
