# Generated manually — quitar orden / cuentas del tipo de activo fijo (tenant).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0038_tipo_activo_fijo_cuenta_contable"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="regladepreciacionactivofijo",
            options={
                "ordering": ["codigo"],
                "permissions": [
                    (
                        "regladepreciacionactivofijo_export",
                        "Exportar tipos de activo",
                    ),
                    (
                        "regladepreciacionactivofijo_print",
                        "Imprimir tipos de activo",
                    ),
                ],
                "verbose_name": "tipo de activo fijo",
                "verbose_name_plural": "tipos de activo fijo",
            },
        ),
        migrations.AlterModelOptions(
            name="tipoactivofijocuentacontable",
            options={
                "ordering": ["tipo_activo_fijo__codigo"],
                "permissions": [
                    (
                        "tipoactivofijocuentacontable_export",
                        "Exportar parametrización contable tipo activo fijo",
                    ),
                    (
                        "tipoactivofijocuentacontable_print",
                        "Imprimir parametrización contable tipo activo fijo",
                    ),
                ],
                "verbose_name": "parametrización contable tipo activo fijo",
                "verbose_name_plural": "parametrizaciones contables tipo activo fijo",
            },
        ),
        migrations.RemoveField(
            model_name="regladepreciacionactivofijo",
            name="cuenta_acumulada",
        ),
        migrations.RemoveField(
            model_name="regladepreciacionactivofijo",
            name="cuenta_gasto",
        ),
        migrations.RemoveField(
            model_name="regladepreciacionactivofijo",
            name="orden",
        ),
    ]
