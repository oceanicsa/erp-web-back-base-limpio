# Token tienda virtual — columna dedicada (esquema)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0110_alter_documento_origen_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="facturacion_qr_public_token",
            field=models.CharField(
                blank=True,
                db_index=True,
                help_text=(
                    "Token del enlace público al crear el pedido tienda virtual. "
                    "Uso interno de autorización; no mostrar al usuario final."
                ),
                max_length=128,
                null=True,
                verbose_name="token público tienda virtual",
            ),
        ),
    ]
