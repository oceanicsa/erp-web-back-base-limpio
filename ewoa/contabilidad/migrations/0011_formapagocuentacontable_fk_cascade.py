import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("contabilidad", "0010_formapagocuentacontable_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="formapagocuentacontable",
            name="cuenta_contable",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="formas_pago_cuenta",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable",
            ),
        ),
        migrations.AlterField(
            model_name="formapagocuentacontable",
            name="forma_pago",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="cuentas_contables",
                to="inventory.formadepago",
                verbose_name="forma de pago",
            ),
        ),
    ]
