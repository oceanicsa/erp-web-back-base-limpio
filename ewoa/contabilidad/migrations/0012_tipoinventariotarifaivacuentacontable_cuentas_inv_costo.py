import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("contabilidad", "0011_tipoinventariotarifaivacuentacontable_cuenta_contable_proceso"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipoinventariotarifaivacuentacontable",
            name="cuenta_contable_costo",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="tipos_inventario_tarifa_iva_costo",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable costo",
            ),
        ),
        migrations.AddField(
            model_name="tipoinventariotarifaivacuentacontable",
            name="cuenta_contable_inventario",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="tipos_inventario_tarifa_iva_inventario",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable inventario",
            ),
        ),
    ]
