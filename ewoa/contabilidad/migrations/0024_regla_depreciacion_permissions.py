# Generated manually — permisos exportar/imprimir tipos de activo

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0023_depreciacion_contabilizar_permission"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="regladepreciacionactivofijo",
            options={
                "ordering": ["orden", "codigo"],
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
                "verbose_name": "regla depreciación activo fijo",
                "verbose_name_plural": "reglas depreciación activo fijo",
            },
        ),
    ]
