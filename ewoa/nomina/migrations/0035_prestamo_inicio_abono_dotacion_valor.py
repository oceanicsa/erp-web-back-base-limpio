from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0034_apoyo_lectiva"),
    ]

    operations = [
        migrations.AddField(
            model_name="prestamo",
            name="fecha_inicio",
            field=models.DateField(
                blank=True,
                null=True,
                verbose_name="fecha de inicio",
            ),
        ),
        migrations.AddField(
            model_name="prestamoperiodo",
            name="valor",
            field=models.DecimalField(
                blank=True,
                decimal_places=6,
                max_digits=20,
                null=True,
                verbose_name="valor",
            ),
        ),
        migrations.AddField(
            model_name="dotacionentrega",
            name="valor",
            field=models.DecimalField(
                decimal_places=6,
                default=Decimal("0"),
                max_digits=20,
                verbose_name="valor",
            ),
        ),
    ]
