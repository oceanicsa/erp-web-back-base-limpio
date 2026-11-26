from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0021_config_formato_banco"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominadetalle",
            name="desprendible_enviado_en",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="desprendible enviado en",
            ),
        ),
    ]
