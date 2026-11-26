from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0025_estandar_delete_documentoitem_permiso"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="limitar_borrar_productos_facturas",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Si está activo, el usuario no puede eliminar productos de "
                    "los movimientos."
                ),
                verbose_name="limitar borrar productos en facturas",
            ),
        ),
    ]
