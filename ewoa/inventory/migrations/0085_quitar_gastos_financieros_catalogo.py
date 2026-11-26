"""Quita gastos FIN no deseados del catálogo maestro (comisiones, intereses, multas)."""

from django.db import migrations


def aplicar_catalogo_sin_gastos_financieros(apps, schema_editor):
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
        ("inventory", "0084_actualizar_seed_gastos_catalogo"),
    ]

    operations = [
        migrations.RunPython(
            aplicar_catalogo_sin_gastos_financieros,
            migrations.RunPython.noop,
        ),
    ]
