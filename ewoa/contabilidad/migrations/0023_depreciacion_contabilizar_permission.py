# Generated manually — permiso contabilizar depreciaciones

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0022_depreciaciones"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="activofijodepreciacion",
            options={
                "ordering": ["descripcion", "id"],
                "permissions": [
                    ("activofijodepreciacion_export", "Exportar activos fijos"),
                    ("activofijodepreciacion_print", "Imprimir activos fijos"),
                    (
                        "depreciacionperiodo_generate",
                        "Calcular/guardar depreciaciones",
                    ),
                    (
                        "depreciacionperiodo_account",
                        "Contabilizar depreciaciones",
                    ),
                ],
                "verbose_name": "activo fijo depreciación",
                "verbose_name_plural": "activos fijos depreciación",
            },
        ),
    ]
