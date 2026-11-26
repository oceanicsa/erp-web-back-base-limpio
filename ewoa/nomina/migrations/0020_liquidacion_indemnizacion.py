from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0019_pila_marca_vac_lr"),
    ]

    operations = [
        migrations.AddField(
            model_name="liquidacioncontrato",
            name="liquidar_indemnizacion",
            field=models.BooleanField(
                default=False,
                verbose_name="liquidar indemnización",
            ),
        ),
        migrations.AddField(
            model_name="liquidacioncontrato",
            name="valor_indemnizacion",
            field=models.DecimalField(
                decimal_places=6,
                default=Decimal("0"),
                max_digits=20,
                verbose_name="valor indemnización",
            ),
        ),
    ]
