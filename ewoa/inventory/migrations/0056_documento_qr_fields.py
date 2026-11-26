# Generated manually

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0055_merge_20260507_1156"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="qr_pending_review",
            field=models.BooleanField(
                default=False,
                help_text="True cuando el cliente confirmó un pedido QR y el operador aún no comanda.",
                verbose_name="pedido QR pendiente de revisión",
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="qr_last_order_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="último pedido QR",
            ),
        ),
    ]
