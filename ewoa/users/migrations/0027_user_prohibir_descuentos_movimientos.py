from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0026_user_limitar_borrar_productos_facturas"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="prohibir_descuentos_movimientos",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Si está activo, el usuario no puede aplicar descuentos en "
                    "ningún movimiento."
                ),
                verbose_name="prohibir descuentos en movimientos",
            ),
        ),
    ]
