from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0097_documento_qr_pagado"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodocumento",
            name="cab_req_propina",
            field=models.SmallIntegerField(
                choices=[
                    (0, "No"),
                    (1, "Si requerido"),
                    (2, "Si opcional"),
                ],
                default=2,
                help_text=(
                    "Si No (0), no se muestra propina al pagar en Facturación ni POS. "
                    "Por defecto Sí opcional."
                ),
                verbose_name="Cabecera requiere propina",
            ),
        ),
    ]
