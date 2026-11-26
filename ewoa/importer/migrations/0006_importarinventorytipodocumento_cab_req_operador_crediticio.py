# cab_req_operador_crediticio en staging de importación

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0005_importarinventorydocumento_estado_interfaz_cxc"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarinventorytipodocumento",
            name="cab_req_operador_crediticio",
            field=models.SmallIntegerField(default=0),
        ),
    ]
