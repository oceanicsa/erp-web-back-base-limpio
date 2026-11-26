import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("cxc", "0015_cuentabancariacaja_numero_cuenta_opcional"),
        ("contabilidad", "0017_cuenta_base_retencion_cuenta_unica"),
    ]

    operations = [
        migrations.CreateModel(
            name="CuentaBancariaCajaCuentaContable",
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
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                (
                    "cuenta_bancaria_caja",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cuenta_contable_param",
                        to="cxc.cuentabancariacaja",
                        verbose_name="cuenta bancaria / caja",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cuentas_bancarias_caja",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable",
                    ),
                ),
            ],
            options={
                "verbose_name": "cuenta bancaria caja cuenta contable",
                "verbose_name_plural": "cuentas bancarias caja cuentas contables",
                "db_table": "ttp_cuenta_bancaria_caja_cuenta_contable",
                "ordering": ["cuenta_bancaria_caja_id"],
                "permissions": [
                    (
                        "cuentabancariacajacuentacontable_export",
                        "Exportar cuentas bancarias caja contables",
                    ),
                    (
                        "cuentabancariacajacuentacontable_print",
                        "Imprimir cuentas bancarias caja contables",
                    ),
                ],
            },
        ),
    ]
