"""Descuento del cupón definido en plantilla, no en campaña."""

from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("marketing", "0008_remove_config_feature_switches"),
    ]

    operations = [
        migrations.AddField(
            model_name="plantillamensajemarketing",
            name="tipo_descuento",
            field=models.CharField(
                choices=[("PORCENTAJE", "Porcentaje"), ("VALOR", "Valor fijo")],
                default="PORCENTAJE",
                max_length=20,
                verbose_name="tipo de descuento",
            ),
        ),
        migrations.AddField(
            model_name="plantillamensajemarketing",
            name="valor_descuento",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("10"),
                max_digits=12,
                verbose_name="valor del descuento",
            ),
        ),
    ]
