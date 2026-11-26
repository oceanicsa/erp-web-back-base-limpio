# Permite cobro real y pago de aplicación de separado con la misma forma de pago.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0129_documentopago_aplicacion_abono_separado"),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name="documentopago",
            unique_together={
                (
                    "documento",
                    "forma_pago",
                    "es_domicilio",
                    "es_aplicacion_abono_separado",
                ),
            },
        ),
    ]
