"""
Migración: Agrega fecha_hasta
en el modelo ImportarInventoryResoluciones.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0002_alter_importarinventorydocumento_origen"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarinventoryresoluciones",
            name="fecha_hasta",
            field=models.DateField(blank=True, null=True),
        ),
    ]
