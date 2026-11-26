# Generated manually

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0062_tipodocumento_dian_defaults"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodocumento",
            name="mostrar_tipo_operacion_dian_en_movimiento",
            field=models.BooleanField(
                default=True,
                help_text=(
                    "Si está desactivado, el movimiento no muestra el campo pero "
                    "usa el tipo de operación DIAN configurado en este tipo de documento."
                ),
                verbose_name="Mostrar tipo de operación DIAN en movimientos",
            ),
        ),
    ]
