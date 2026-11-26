from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("woocommerce", "0002_ecommerce_connection"),
    ]

    operations = [
        migrations.AddField(
            model_name="ecommerceconnection",
            name="pedido_bodega_id",
            field=models.PositiveIntegerField(
                blank=True,
                default=None,
                null=True,
                verbose_name="ID bodega para pedidos Woo",
            ),
        ),
        migrations.AddField(
            model_name="ecommerceconnection",
            name="pedido_tipo_documento_id",
            field=models.PositiveIntegerField(
                blank=True,
                default=None,
                null=True,
                verbose_name="ID tipo de documento para pedidos Woo",
            ),
        ),
    ]
