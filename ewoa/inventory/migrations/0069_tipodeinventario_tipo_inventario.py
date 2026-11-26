from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0068_producto_view_precios_permiso"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodeinventario",
            name="tipo_inventario",
            field=models.SmallIntegerField(
                choices=[
                    (0, "No definido"),
                    (1, "Mercancía"),
                    (2, "Servicio"),
                    (3, "Materia prima"),
                    (4, "Activo fijo"),
                ],
                default=0,
                verbose_name="tipo inventario",
            ),
        ),
    ]
