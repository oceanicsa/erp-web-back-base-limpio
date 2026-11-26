# ICUI / IBUA — cuentas globales gastos (espejo impuesto consumo).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0083_tipo_inventario_tarifa_iva_devoluciones"),
    ]

    operations = [
        migrations.CreateModel(
            name="GastoImpuestoIcuiCuentaContable",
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
                (
                    "registro_unico",
                    models.BooleanField(
                        default=True,
                        editable=False,
                        verbose_name="registro único",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="gasto_impuesto_icui",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable ICUI",
                    ),
                ),
            ],
            options={
                "verbose_name": "gasto impuesto ICUI cuenta contable",
                "verbose_name_plural": "gasto impuesto ICUI cuentas contables",
                "db_table": "ttp_gasto_impuesto_icui_cuenta_contable",
                "ordering": ["id"],
            },
        ),
        migrations.CreateModel(
            name="GastoImpuestoIbuaCuentaContable",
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
                (
                    "registro_unico",
                    models.BooleanField(
                        default=True,
                        editable=False,
                        verbose_name="registro único",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="gasto_impuesto_ibua",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable IBUA",
                    ),
                ),
            ],
            options={
                "verbose_name": "gasto impuesto IBUA cuenta contable",
                "verbose_name_plural": "gasto impuesto IBUA cuentas contables",
                "db_table": "ttp_gasto_impuesto_ibua_cuenta_contable",
                "ordering": ["id"],
            },
        ),
        migrations.AddConstraint(
            model_name="gastoimpuestoicuicuentacontable",
            constraint=models.UniqueConstraint(
                fields=("registro_unico",),
                name="uq_ttp_gasto_impuesto_icui_singleton",
            ),
        ),
        migrations.AddConstraint(
            model_name="gastoimpuestoibuacuentacontable",
            constraint=models.UniqueConstraint(
                fields=("registro_unico",),
                name="uq_ttp_gasto_impuesto_ibua_singleton",
            ),
        ),
    ]
