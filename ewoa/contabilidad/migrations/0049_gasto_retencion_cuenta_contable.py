# Parametrización de retención por gasto individual.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0048_grupo_retencion_concepto"),
        ("inventory", "0080_log_retencion_aplicada"),
    ]

    operations = [
        migrations.CreateModel(
            name="GastoRetencionCuentaContable",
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
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "concepto_retencion",
                    models.ForeignKey(
                        help_text=(
                            "Catálogo admin (réplica). Las tarifas % se leen del "
                            "concepto; no son editables en esta parametrización."
                        ),
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="parametrizaciones_gasto",
                        to="contabilidad.conceptoretencion",
                        verbose_name="concepto de retención",
                    ),
                ),
                (
                    "cuenta_retefuente_declarante",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="gasto_ret_rf_decl",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta retefuente declarante",
                    ),
                ),
                (
                    "cuenta_retefuente_no_declarante",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="gasto_ret_rf_no_decl",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta retefuente no declarante",
                    ),
                ),
                (
                    "cuenta_reteica_declarante",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="gasto_ret_ri_decl",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta reteica declarante",
                    ),
                ),
                (
                    "cuenta_reteica_no_declarante",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="gasto_ret_ri_no_decl",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta reteica no declarante",
                    ),
                ),
                (
                    "gasto",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="retencion_cuenta_contable_param",
                        to="inventory.gasto",
                        verbose_name="gasto",
                    ),
                ),
            ],
            options={
                "verbose_name": "gasto retención cuenta contable",
                "verbose_name_plural": "gastos retenciones cuentas contables",
                "db_table": "ttp_gasto_retencion_cuenta_contable",
                "ordering": ["gasto_id"],
                "permissions": [
                    (
                        "gastoretencioncuentacontable_export",
                        "Exportar gastos retenciones cuentas",
                    ),
                    (
                        "gastoretencioncuentacontable_print",
                        "Imprimir gastos retenciones cuentas",
                    ),
                ],
            },
        ),
    ]
