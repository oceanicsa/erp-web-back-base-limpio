# Generated manually — CASCADE FKs + codigo max_length 250 (diccionario EWO)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0092_productoterceromapeo"),
    ]

    operations = [
        migrations.AlterField(
            model_name="productoterceromapeo",
            name="codigo_producto_proveedor",
            field=models.CharField(
                max_length=250, verbose_name="código producto proveedor"
            ),
        ),
        migrations.AlterField(
            model_name="productoterceromapeo",
            name="producto",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="mapeos_terceros",
                to="inventory.producto",
                verbose_name="producto ERP",
            ),
        ),
        migrations.AlterField(
            model_name="productoterceromapeo",
            name="tercero",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="productos_mapeo",
                to="common.tercero",
                verbose_name="tercero (proveedor)",
            ),
        ),
    ]
