# Generated manually

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0119_merge_20261020_1158"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodocumento",
            name="mostrar_en_accesos_rapidos_facturacion",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Si está activo, el tipo aparece al final de accesos "
                    "rápidos del submenú Facturación."
                ),
                verbose_name="Mostrar en accesos rápidos de facturación",
            ),
        ),
        migrations.AddField(
            model_name="tipodocumento",
            name="mostrar_en_transacciones_facturacion",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Si está activo, el tipo aparece en el submenú "
                    "Transacciones de Facturación."
                ),
                verbose_name="Mostrar en transacciones de facturación",
            ),
        ),
    ]
