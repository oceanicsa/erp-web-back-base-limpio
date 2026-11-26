# Generated manually for hito 3 meses Oceanic

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0019_oceanic_diploma_primer_mes"),
    ]

    operations = [
        migrations.AlterField(
            model_name="oceaniclogro",
            name="codigo",
            field=models.CharField(
                choices=[
                    ("primera_venta", "Primera venta registrada"),
                    ("racha_10_ventas", "Constante"),
                    ("cumpleanos_3m", "3 meses con Oceanic"),
                    ("cumpleanos_6m", "6 meses con Oceanic"),
                    ("cumpleanos_1a", "Primer año con Oceanic"),
                    ("cumpleanos_3a", "Veterano Oceanic"),
                ],
                max_length=64,
                unique=True,
            ),
        ),
    ]
