# Generated manually for aniversarios Oceanic

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0015_oceanicrachaventas"),
    ]

    operations = [
        migrations.AddField(
            model_name="oceaniclogro",
            name="datos_extra",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AlterField(
            model_name="oceaniclogro",
            name="codigo",
            field=models.CharField(
                choices=[
                    ("primera_venta", "Primera venta registrada"),
                    ("racha_10_ventas", "Constante"),
                    ("cumpleanos_6m", "6 meses con Oceanic"),
                    ("cumpleanos_1a", "Primer año con Oceanic"),
                    ("cumpleanos_3a", "Veterano Oceanic"),
                ],
                max_length=64,
                unique=True,
            ),
        ),
    ]
