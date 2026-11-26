from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0113_migrar_fqr_token_desde_observaciones"),
    ]

    operations = [
        migrations.AddField(
            model_name="grupo",
            name="usar_en_facturacion",
            field=models.BooleanField(
                default=True,
                verbose_name="usar en facturación",
            ),
        ),
    ]
