"""Migración Fase 2 — borrador por período y valores de previsualización."""

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("contabilidad", "0031_borrador_impuesto_fase1"),
    ]

    operations = [
        migrations.CreateModel(
            name="BorradorImpuestoDeclaracion",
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
                    "tipo_impuesto",
                    models.PositiveSmallIntegerField(
                        choices=[
                            (1, "IVA — Formulario 300"),
                            (2, "Retención en la fuente — Formulario 350"),
                            (3, "Industria y Comercio — Autorretención ICA"),
                        ],
                        db_index=True,
                        verbose_name="tipo de impuesto",
                    ),
                ),
                ("anio", models.PositiveIntegerField(db_index=True, verbose_name="año")),
                ("mes", models.PositiveSmallIntegerField(db_index=True, verbose_name="mes")),
                (
                    "estado",
                    models.PositiveSmallIntegerField(
                        choices=[(1, "Borrador"), (2, "Definitivo")],
                        db_index=True,
                        default=1,
                        verbose_name="estado",
                    ),
                ),
                (
                    "calculado_en",
                    models.DateTimeField(blank=True, null=True, verbose_name="calculado en"),
                ),
                (
                    "marcado_definitivo_en",
                    models.DateTimeField(
                        blank=True,
                        null=True,
                        verbose_name="marcado definitivo en",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="creado en")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="actualizado en")),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="borradores_impuesto_creados",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="creado por",
                    ),
                ),
                (
                    "marcado_definitivo_por",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="borradores_impuesto_definitivos",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="marcado definitivo por",
                    ),
                ),
            ],
            options={
                "verbose_name": "declaración borrador impuesto",
                "verbose_name_plural": "declaraciones borrador impuesto",
                "db_table": "ctp_borrador_impuesto_declaracion",
                "ordering": ["-anio", "-mes", "tipo_impuesto"],
                "permissions": [
                    (
                        "borradorimpuestodeclaracion_generate",
                        "Generar previsualización borrador de impuestos",
                    ),
                    (
                        "borradorimpuestodeclaracion_definitivo",
                        "Marcar borrador de impuestos como definitivo",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="BorradorImpuestoDeclaracionValor",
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
                    "valor_calculado",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        max_digits=21,
                        null=True,
                        verbose_name="valor calculado",
                    ),
                ),
                (
                    "valor_manual",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        max_digits=21,
                        null=True,
                        verbose_name="valor manual",
                    ),
                ),
                ("es_manual", models.BooleanField(default=False, verbose_name="es manual")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="actualizado en")),
                (
                    "casilla",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="valores_declaracion",
                        to="contabilidad.borradorimpuestocasilla",
                        verbose_name="casilla",
                    ),
                ),
                (
                    "declaracion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="valores",
                        to="contabilidad.borradorimpuestodeclaracion",
                        verbose_name="declaración",
                    ),
                ),
            ],
            options={
                "verbose_name": "valor declaración borrador impuesto",
                "verbose_name_plural": "valores declaración borrador impuesto",
                "db_table": "ctp_borrador_impuesto_declaracion_valor",
            },
        ),
        migrations.AddConstraint(
            model_name="borradorimpuestodeclaracion",
            constraint=models.UniqueConstraint(
                fields=("tipo_impuesto", "anio", "mes"),
                name="uq_ctp_borrador_imp_decl_tipo_periodo",
            ),
        ),
        migrations.AddConstraint(
            model_name="borradorimpuestodeclaracionvalor",
            constraint=models.UniqueConstraint(
                fields=("declaracion", "casilla"),
                name="uq_ctp_borrador_imp_decl_valor_casilla",
            ),
        ),
    ]
