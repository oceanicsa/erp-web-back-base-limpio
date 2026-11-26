"""Facturación masiva: permitir repetir terceros en el mismo periodo."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0136_cab_req_documento_externo_compra_clases_456"),
    ]

    operations = [
        migrations.AddField(
            model_name="facturacionmasivaejecucion",
            name="permitir_repetir_periodo",
            field=models.BooleanField(default=False, verbose_name="permitir repetir periodo"),
        ),
    ]
