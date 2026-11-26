# Permiso dedicado para el dashboard de indicadores contables (HU-IND-001).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0030_merge_20260710_1156"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="plandecuentas",
            options={
                "ordering": ["cuenta_contable"],
                "permissions": [
                    (
                        "view_indicadorescontables",
                        "Ver indicadores contables",
                    ),
                ],
                "verbose_name": "plan de cuentas",
                "verbose_name_plural": "plan de cuentas",
            },
        ),
    ]
