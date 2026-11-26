"""
Migración Fase 1 — borrador de impuestos (HU-BI-001).

Crea:
    - ``ctp_borrador_impuesto_casilla``
    - ``ctp_borrador_impuesto_parametrizacion`` (+ permiso configure)

Ejecuta seed de casillas 300/350/ICA vía ``borrador_impuesto_casilla_seed``.
"""

from django.db import migrations, models


def seed_casillas_borrador_impuesto(apps, schema_editor):
    """Inserta o actualiza el catálogo de casillas desde el seed del anexo HU."""
    from ewoa.contabilidad.data.borrador_impuesto_casilla_seed import (
        filas_casillas_borrador_impuesto,
    )

    # migrate_empresa usa alias distinto de ``default``; el ORM debe apuntar ahí.
    db_alias = schema_editor.connection.alias
    Casilla = apps.get_model("contabilidad", "BorradorImpuestoCasilla")
    for (
        tipo_impuesto,
        numero_casilla,
        concepto,
        seccion,
        orden,
        es_parametrizable,
        grupo_concepto,
        tipo_par,
    ) in filas_casillas_borrador_impuesto():
        Casilla.objects.using(db_alias).update_or_create(
            tipo_impuesto=tipo_impuesto,
            numero_casilla=numero_casilla,
            defaults={
                "concepto": concepto,
                "seccion": seccion,
                "orden": orden,
                "es_parametrizable": es_parametrizable,
                "grupo_concepto": grupo_concepto or "",
                "tipo_par": tipo_par or "",
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0030_merge_20260710_1156"),
    ]

    operations = [
        migrations.CreateModel(
            name="BorradorImpuestoCasilla",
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
                (
                    "numero_casilla",
                    models.CharField(
                        db_index=True,
                        max_length=10,
                        verbose_name="número de casilla",
                    ),
                ),
                (
                    "concepto",
                    models.CharField(max_length=250, verbose_name="concepto"),
                ),
                (
                    "seccion",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=120,
                        verbose_name="sección",
                    ),
                ),
                (
                    "orden",
                    models.PositiveIntegerField(
                        db_index=True, default=0, verbose_name="orden"
                    ),
                ),
                (
                    "es_parametrizable",
                    models.BooleanField(
                        default=True,
                        help_text="False para totales calculados por la DIAN.",
                        verbose_name="es parametrizable",
                    ),
                ),
                (
                    "grupo_concepto",
                    models.CharField(
                        blank=True,
                        default="",
                        help_text="Agrupa pares base/retención en el formulario 350.",
                        max_length=120,
                        verbose_name="grupo concepto",
                    ),
                ),
                (
                    "tipo_par",
                    models.CharField(
                        blank=True,
                        default="",
                        help_text="base | retencion en formulario 350.",
                        max_length=12,
                        verbose_name="tipo par",
                    ),
                ),
            ],
            options={
                "verbose_name": "casilla borrador impuesto",
                "verbose_name_plural": "casillas borrador impuesto",
                "db_table": "ctp_borrador_impuesto_casilla",
                "ordering": ["tipo_impuesto", "orden", "numero_casilla"],
            },
        ),
        migrations.CreateModel(
            name="BorradorImpuestoParametrizacion",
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
                    "formula",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text="Expresión con cuentas PUC y operadores +, −, ×, /. Vacío = manual.",
                        verbose_name="fórmula",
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
                    "casilla",
                    models.OneToOneField(
                        on_delete=models.deletion.CASCADE,
                        related_name="parametrizacion",
                        to="contabilidad.borradorimpuestocasilla",
                        verbose_name="casilla",
                    ),
                ),
            ],
            options={
                "verbose_name": "parametrización borrador impuesto",
                "verbose_name_plural": "parametrizaciones borrador impuesto",
                "db_table": "ctp_borrador_impuesto_parametrizacion",
                "permissions": [
                    (
                        "borradorimpuestoparametrizacion_configure",
                        "Configurar borrador de impuestos",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="borradorimpuestocasilla",
            constraint=models.UniqueConstraint(
                fields=("tipo_impuesto", "numero_casilla"),
                name="uq_ctp_borrador_imp_casilla_tipo_num",
            ),
        ),
        migrations.RunPython(
            seed_casillas_borrador_impuesto,
            migrations.RunPython.noop,
        ),
    ]
