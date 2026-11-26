"""Catálogo gastos HU-01 v2. No asigna conceptos de retención."""

from django.db import migrations


def aplicar_seed_gastos_v2(apps, schema_editor):
    from ewoa.inventory.services.poblar_gastos_catalogo_loader import (
        poblar_gastos_catalogo,
    )

    db_alias = schema_editor.connection.alias
    poblar_gastos_catalogo(
        using=db_alias,
        apps=apps,
        asignar_conceptos=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0083_documento_impuesto"),
    ]

    operations = [
        migrations.RunPython(aplicar_seed_gastos_v2, migrations.RunPython.noop),
    ]
