from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0015_importarcoretercero_contacto_y_direccion"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarinventoryformadepago",
            name="es_efectivo",
            field=models.BooleanField(blank=True, default=False, null=True),
        ),
        migrations.AddField(
            model_name="importarinventoryformadepago",
            name="para_compras",
            field=models.BooleanField(blank=True, default=False, null=True),
        ),
        migrations.AddField(
            model_name="importarinventoryformadepago",
            name="para_ventas",
            field=models.BooleanField(blank=True, default=False, null=True),
        ),
        migrations.AddField(
            model_name="importarinventorytipodocumento",
            name="modo_interfaz_cxp",
            field=models.SmallIntegerField(default=0),
        ),
    ]
