from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0009_usuariotipodocumentopermitido"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="solo_tipos_factura_venta_compra",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Si está activo, el usuario solo puede usar tipos de documento "
                    "cuya clase sea factura de venta o factura de compra."
                ),
                verbose_name="solo tipos factura venta y compra",
            ),
        ),
        migrations.DeleteModel(
            name="UsuarioTipoDocumentoPermitido",
        ),
    ]
