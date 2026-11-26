from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0020_liquidacion_indemnizacion"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaempresaconfig",
            name="formato_bancolombia",
            field=models.CharField(
                blank=True,
                default="",
                max_length=8,
                verbose_name="formato Bancolombia",
            ),
        ),
        migrations.AddField(
            model_name="nominaempresaconfig",
            name="cuenta_pagadora",
            field=models.CharField(
                blank=True,
                default="",
                max_length=20,
                verbose_name="cuenta pagadora",
            ),
        ),
        migrations.AddField(
            model_name="nominaempresaconfig",
            name="tipo_cuenta_pagadora",
            field=models.CharField(
                blank=True,
                default="",
                max_length=4,
                verbose_name="tipo de cuenta pagadora",
            ),
        ),
    ]
