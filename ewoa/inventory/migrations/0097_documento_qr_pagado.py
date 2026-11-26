from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0096_documento_qr_awaiting_payment"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="qr_pagado",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text=(
                    "True cuando Wompi confirmó el pago del pedido QR. "
                    "La mesa sigue abierta; el Touch solo refleja (HU-03/HU-04). "
                    "No equivale a estado_pago=PAGADO del cierre de caja."
                ),
                verbose_name="pedido QR pagado (Wompi)",
            ),
        ),
    ]
