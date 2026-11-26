from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0020_dian_exogena_concepto_detalle"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="dianexogenaconcepto",
            options={
                "ordering": ["formato_id", "concepto"],
                "permissions": [
                    (
                        "dianexogenaconcepto_export",
                        "Exportar conceptos exógena",
                    ),
                    (
                        "dianexogenaconcepto_print",
                        "Imprimir conceptos exógena",
                    ),
                ],
                "verbose_name": "concepto exógena DIAN",
                "verbose_name_plural": "conceptos exógena DIAN",
            },
        ),
    ]
