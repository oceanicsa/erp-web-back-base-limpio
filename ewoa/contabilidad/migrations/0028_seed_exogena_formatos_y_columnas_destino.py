from django.db import migrations


def seed_exogena_catalogo(apps, schema_editor):
    from ewoa.contabilidad.data.exogena_catalog_seed import (
        seed_formatos_y_columnas_destino,
    )

    seed_formatos_y_columnas_destino(
        apps,
        schema_editor,
        tabla_formato="ctp_dian_exogena_formato",
        tabla_columna="ctp_dian_exogena_columna_destino",
    )


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0027_dian_exogena_columna_destino"),
    ]

    operations = [
        migrations.RunPython(seed_exogena_catalogo, migrations.RunPython.noop),
    ]
