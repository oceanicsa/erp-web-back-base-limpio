from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0095_merge_20260821_0955"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="qr_awaiting_payment",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text=(
                    "True mientras el pago obligatorio por QR no está confirmado; "
                    "no debe mostrarse en Touch (HU-01/HU-03)."
                ),
                verbose_name="pedido QR pendiente de pago",
            ),
        ),
    ]
