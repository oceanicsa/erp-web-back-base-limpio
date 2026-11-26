import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cxc", "0005_recibofacturapagada"),
    ]

    operations = [
        migrations.AlterField(
            model_name="recibofacturapagada",
            name="documento",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="recibos_factura_pagada",
                to="inventory.documento",
                verbose_name="documento",
            ),
        ),
        migrations.AddConstraint(
            model_name="recibofacturapagada",
            constraint=models.UniqueConstraint(
                fields=("recibo_caja", "documento"),
                name="cxc_uq_recibo_documento",
            ),
        ),
    ]
