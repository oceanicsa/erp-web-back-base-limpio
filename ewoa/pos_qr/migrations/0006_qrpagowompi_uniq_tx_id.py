from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pos_qr", "0005_pasarela_wompi_webhook_index_unmanaged"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="qrpagowompi",
            constraint=models.UniqueConstraint(
                condition=~models.Q(wompi_transaction_id=""),
                fields=("wompi_transaction_id",),
                name="uniq_qr_pago_wompi_tx_id_nonempty",
            ),
        ),
    ]
