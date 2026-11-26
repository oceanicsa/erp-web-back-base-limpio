# Generated manually for HU-04 — parametrización contable de gastos.

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0079_gasto_foto"),
        ("contabilidad", "0036_merge_20260716_1558"),
    ]

    operations = [
        migrations.CreateModel(
            name="GastoImpuestoConsumoCuentaContable",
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
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="gasto_impuesto_consumo",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable impuesto al consumo",
                    ),
                ),
            ],
            options={
                "verbose_name": "gasto impuesto consumo cuenta contable",
                "verbose_name_plural": "gasto impuesto consumo cuentas contables",
                "db_table": "ttp_gasto_impuesto_consumo_cuenta_contable",
                "ordering": ["id"],
            },
        ),
        migrations.CreateModel(
            name="GastoCuentaContable",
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
                    "cuenta_contable_gasto",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="gastos_cuenta_gasto",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable de gasto",
                    ),
                ),
                (
                    "cuenta_contable_iva",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="gastos_cuenta_iva",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable de IVA",
                    ),
                ),
                (
                    "gasto",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cuenta_contable_param",
                        to="inventory.gasto",
                        verbose_name="gasto",
                    ),
                ),
            ],
            options={
                "verbose_name": "gasto cuenta contable",
                "verbose_name_plural": "gastos cuentas contables",
                "db_table": "ttp_gasto_cuenta_contable",
                "ordering": ["gasto_id"],
                "permissions": [
                    ("gastocuentacontable_export", "Exportar gastos cuentas contables"),
                    ("gastocuentacontable_print", "Imprimir gastos cuentas contables"),
                ],
            },
        ),
    ]
