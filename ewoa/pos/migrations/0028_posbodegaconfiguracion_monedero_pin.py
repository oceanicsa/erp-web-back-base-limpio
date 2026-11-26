from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0027_posbodegaconfiguracion_impresora_monedero"),
    ]

    operations = [
        migrations.AddField(
            model_name="posbodegaconfiguracion",
            name="monedero_pin",
            field=models.PositiveSmallIntegerField(
                default=0,
                help_text="0 = conector pin 2, 1 = conector pin 5 (ESC/POS).",
                verbose_name="pin cajón monedero",
            ),
        ),
    ]
