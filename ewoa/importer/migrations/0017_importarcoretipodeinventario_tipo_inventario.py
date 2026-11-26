from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0016_forma_pago_y_tipo_documento_campos"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="tipo_inventario",
            field=models.SmallIntegerField(default=0),
        ),
    ]
