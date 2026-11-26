# Clasificación de tipos de inventario (importación / formulario)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0063_tipodocumento_mostrar_tipo_operacion_dian_en_movimiento"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodeinventario",
            name="controla_inventario",
            field=models.BooleanField(
                default=False, verbose_name="controla inventario"
            ),
        ),
        migrations.AddField(
            model_name="tipodeinventario",
            name="es_servicio",
            field=models.BooleanField(default=False, verbose_name="es servicio"),
        ),
        migrations.AddField(
            model_name="tipodeinventario",
            name="es_activo_fijo",
            field=models.BooleanField(default=False, verbose_name="es activo fijo"),
        ),
        migrations.AddField(
            model_name="tipodeinventario",
            name="es_insumo",
            field=models.BooleanField(default=False, verbose_name="es insumo"),
        ),
        migrations.AddField(
            model_name="tipodeinventario",
            name="es_producto_final",
            field=models.BooleanField(
                default=False, verbose_name="es producto final"
            ),
        ),
        migrations.AddField(
            model_name="tipodeinventario",
            name="es_combo",
            field=models.BooleanField(default=False, verbose_name="es combo"),
        ),
    ]
