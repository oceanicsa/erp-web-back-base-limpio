from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0028_merge_credencial_dian_y_0027"),
    ]

    operations = [
        migrations.AddField(
            model_name="suscriptorempresa",
            name="correo_fc_buzon_activo",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text=(
                    "True si el tenant tiene buzón de factura compra por correo "
                    "activo. Índice para el cron procesar_correos_factura_compra."
                ),
                verbose_name="buzón correo FC activo",
            ),
        ),
    ]
