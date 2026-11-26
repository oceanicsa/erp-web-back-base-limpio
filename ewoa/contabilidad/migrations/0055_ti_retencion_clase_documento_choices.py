# Choices, índice y CheckConstraint en clase_documento (parametrización retención TI).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0054_ti_retencion_cuentas_protect"),
    ]

    operations = [
        migrations.AlterField(
            model_name="tipoinventarioretencioncuentacontable",
            name="clase_documento",
            field=models.SmallIntegerField(
                choices=[
                    (1, "Factura venta"),
                    (4, "Factura compra"),
                    (7, "Documento soporte"),
                ],
                db_index=True,
                verbose_name="clase de documento",
            ),
        ),
        migrations.AddConstraint(
            model_name="tipoinventarioretencioncuentacontable",
            constraint=models.CheckConstraint(
                check=models.Q(clase_documento__in=[1, 4, 7]),
                name="chk_inp_ti_ret_clase_documento",
            ),
        ),
    ]
