# El esquema de pos_qr_pasarela_wompi_webhook_index lo posee admin-back
# (core.0060_pasarela_wompi_webhook_index). El ERP solo consume la tabla.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("pos_qr", "0004_qr_pago_wompi"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="pasarelawompiwebhookindex",
            options={
                "managed": False,
                "db_table": "pos_qr_pasarela_wompi_webhook_index",
                "verbose_name": "índice webhook Wompi",
                "verbose_name_plural": "índices webhook Wompi",
            },
        ),
    ]
