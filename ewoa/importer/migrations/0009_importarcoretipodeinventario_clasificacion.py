from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0008_importarinventoryproducto_detalles_y_campos"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="activo",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="controla_inventario",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="es_servicio",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="es_activo_fijo",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="es_insumo",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="es_producto_final",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="es_combo",
            field=models.BooleanField(default=False),
        ),
    ]
