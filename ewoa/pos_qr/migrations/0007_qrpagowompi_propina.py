# Propina en checkout QR Wompi

from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pos_qr", "0006_qrpagowompi_uniq_tx_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="qrpagowompi",
            name="propina",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0"),
                max_digits=18,
                verbose_name="propina (COP)",
            ),
        ),
    ]
