"""Quita el gasto seed «Pruebas» (G000117) del catálogo maestro."""

from django.db import migrations


def aplicar_catalogo_sin_pruebas(apps, schema_editor):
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
        ("inventory", "0085_quitar_gastos_financieros_catalogo"),
    ]

    operations = [
        migrations.RunPython(
            aplicar_catalogo_sin_pruebas,
            migrations.RunPython.noop,
        ),
    ]
