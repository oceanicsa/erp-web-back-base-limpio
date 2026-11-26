"""
Migración: Agrega fecha_hasta en el modelo Resolucion.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        (
            "inventory",
            "0019_rename_inventory_f_sqs_msg_idx_inventory_f_sqs_mes_3c3aba_idx_and_more",
        ),
    ]

    operations = [
        migrations.AddField(
            model_name="resolucion",
            name="fecha_hasta",
            field=models.DateField(
                blank=True,
                null=True,
                verbose_name="fecha hasta (fin vigencia)",
            ),
        ),
    ]
