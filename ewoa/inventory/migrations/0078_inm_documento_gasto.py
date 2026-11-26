"""HU-02: líneas de gasto en FC + modo_detalle en documento."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0077_ttp_gastos"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="modo_detalle",
            field=models.SmallIntegerField(
                choices=[(1, "Producto"), (2, "Gasto")],
                db_index=True,
                default=1,
                help_text=(
                    "HU-02: PRODUCTO o GASTO. Interno para motor contable e informes; "
                    "inmutable una vez contabilizado (RN-06)."
                ),
                verbose_name="modo detalle",
            ),
        ),
        migrations.CreateModel(
            name="GastoDocumento",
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
                    "activo",
                    models.BooleanField(
                        blank=False, default=True, null=False, verbose_name="activo"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "valor_base",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        verbose_name="valor base",
                    ),
                ),
                (
                    "porcentaje_iva",
                    models.DecimalField(
                        decimal_places=4,
                        default=0,
                        help_text="Opcional (RN-08). Digitación manual.",
                        max_digits=8,
                        verbose_name="porcentaje IVA",
                    ),
                ),
                (
                    "valor_iva",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        help_text="Calculado: valor_base × % IVA / 100",
                        max_digits=20,
                        verbose_name="valor IVA",
                    ),
                ),
                (
                    "porcentaje_consumo",
                    models.DecimalField(
                        decimal_places=4,
                        default=0,
                        help_text="Opcional (RN-08). Digitación manual.",
                        max_digits=8,
                        verbose_name="porcentaje impuesto al consumo",
                    ),
                ),
                (
                    "valor_consumo",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        help_text="Calculado: valor_base × % consumo / 100",
                        max_digits=20,
                        verbose_name="valor impuesto al consumo",
                    ),
                ),
                (
                    "valor_total",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        help_text="valor_base + valor_iva + valor_consumo",
                        max_digits=20,
                        verbose_name="valor total",
                    ),
                ),
                (
                    "observacion",
                    models.TextField(
                        blank=True, null=True, verbose_name="observación"
                    ),
                ),
                (
                    "documento",
                    models.ForeignKey(
                        db_index=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="gastos_documento",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
                (
                    "gasto",
                    models.ForeignKey(
                        db_index=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="documentos_gasto",
                        to="inventory.gasto",
                        verbose_name="gasto",
                    ),
                ),
            ],
            options={
                "verbose_name": "gasto documento",
                "verbose_name_plural": "gastos documento",
                "db_table": "inm_documento_gasto",
                "ordering": ["id"],
            },
        ),
        migrations.AddIndex(
            model_name="gastodocumento",
            index=models.Index(
                fields=["documento"], name="inm_doc_gasto_documento_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="gastodocumento",
            index=models.Index(fields=["gasto"], name="inm_doc_gasto_gasto_idx"),
        ),
    ]
