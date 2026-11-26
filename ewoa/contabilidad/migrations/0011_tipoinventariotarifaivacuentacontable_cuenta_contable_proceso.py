# Generated manually for HU tipo inventario cuenta contable

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0010_tipoinventariocuentacontable_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipoinventariotarifaivacuentacontable",
            name="cuenta_contable_proceso",
            field=models.ForeignKey(
                db_column="cuenta_contable_proc",
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="tipos_inventario_tarifa_iva_proceso",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable proceso",
            ),
        ),
    ]
