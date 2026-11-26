from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0022_dian_exogena_cuenta_identificador_nullable"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="dianexogenacuentacontable",
            options={
                "ordering": ["concepto_id", "cuenta_contable_id"],
                "permissions": [
                    (
                        "dianexogenacuentacontable_export",
                        "Exportar cuentas concepto exógena",
                    ),
                    (
                        "dianexogenacuentacontable_print",
                        "Imprimir cuentas concepto exógena",
                    ),
                ],
                "verbose_name": "cuenta contable exógena",
                "verbose_name_plural": "cuentas contables exógena",
            },
        ),
    ]
