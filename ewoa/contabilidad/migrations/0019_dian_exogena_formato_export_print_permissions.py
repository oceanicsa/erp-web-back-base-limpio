from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0018_dian_exogena_formato_concepto"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="dianexogenaformato",
            options={
                "ordering": ["formato"],
                "permissions": [
                    (
                        "dianexogenaformato_export",
                        "Exportar formatos exógena",
                    ),
                    (
                        "dianexogenaformato_print",
                        "Imprimir formatos exógena",
                    ),
                ],
                "verbose_name": "formato exógena DIAN",
                "verbose_name_plural": "formatos exógena DIAN",
            },
        ),
    ]
