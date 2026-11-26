# WhatsApp en documentos no electrónicos (sin registro DIAN)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0130_documentopago_unique_incluye_aplicacion_abono"),
    ]

    operations = [
        migrations.AlterField(
            model_name="documentoelectronicoenviowhatsapp",
            name="documento_electronico",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="envios_whatsapp",
                to="inventory.documentoelectronico",
            ),
        ),
    ]
