from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0013_alter_importarinventoryproducto_precio"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarcoretipodeinventario",
            name="concepto_compra",
            field=models.SmallIntegerField(default=0),
        ),
    ]
