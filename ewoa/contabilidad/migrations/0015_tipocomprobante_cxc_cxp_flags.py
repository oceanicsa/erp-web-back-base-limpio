from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0014_merge_20260619_1655"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipocomprobante",
            name="cxc_recibo_de_caja",
            field=models.BooleanField(default=False, verbose_name="CxC recibo de caja"),
        ),
        migrations.AddField(
            model_name="tipocomprobante",
            name="cxp_comprobante_de_egreso",
            field=models.BooleanField(
                default=False, verbose_name="CxP comprobante de egreso"
            ),
        ),
    ]
