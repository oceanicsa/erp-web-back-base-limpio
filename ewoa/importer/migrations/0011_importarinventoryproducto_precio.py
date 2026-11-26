# Columna opcional de precio (lista 1) en importación de productos

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0010_importarinventoryproducto_campos_opcionales"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarinventoryproducto",
            name="precio",
            field=models.DecimalField(
                blank=True,
                decimal_places=4,
                max_digits=12,
                null=True,
            ),
        ),
    ]
