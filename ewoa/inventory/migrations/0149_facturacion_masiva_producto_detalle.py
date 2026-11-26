"""Descuento y observación por producto en facturación masiva."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0148_producto_bodega_codigo_externo"),
    ]

    operations = [
        migrations.AddField(
            model_name="facturacionmasivaterceroproducto",
            name="descuento_porcentaje",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=5, null=True
            ),
        ),
        migrations.AddField(
            model_name="facturacionmasivaterceroproducto",
            name="descuento_valor",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=12, null=True
            ),
        ),
        migrations.AddField(
            model_name="facturacionmasivaterceroproducto",
            name="observacion",
            field=models.TextField(blank=True, default=""),
        ),
    ]