from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0013_alter_importarinventoryproducto_precio"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarcoretercero",
            name="nombre_1",
            field=models.CharField(
                blank=True, max_length=100, verbose_name="primer nombre"
            ),
        ),
        migrations.AddField(
            model_name="importarcoretercero",
            name="nombre_2",
            field=models.CharField(
                blank=True, max_length=100, verbose_name="segundo nombre"
            ),
        ),
        migrations.AddField(
            model_name="importarcoretercero",
            name="apellido_1",
            field=models.CharField(
                blank=True, max_length=100, verbose_name="primer apellido"
            ),
        ),
        migrations.AddField(
            model_name="importarcoretercero",
            name="apellido_2",
            field=models.CharField(
                blank=True, max_length=100, verbose_name="segundo apellido"
            ),
        ),
        migrations.AddField(
            model_name="importarcoretercero",
            name="descripcion",
            field=models.CharField(
                blank=True, max_length=250, verbose_name="descripción (legado)"
            ),
        ),
    ]
