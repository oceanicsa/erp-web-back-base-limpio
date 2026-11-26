from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0014_importarcoretercero_nombres_apellidos"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarcoretercero",
            name="ciudad_descripcion",
            field=models.CharField(blank=True, max_length=250, verbose_name="ciudad"),
        ),
        migrations.AddField(
            model_name="importarcoretercero",
            name="correo_electronico",
            field=models.CharField(
                blank=True, max_length=200, verbose_name="correo electrónico"
            ),
        ),
        migrations.AddField(
            model_name="importarcoretercero",
            name="direccion",
            field=models.CharField(blank=True, max_length=200, verbose_name="dirección"),
        ),
        migrations.AddField(
            model_name="importarcoretercero",
            name="telefono",
            field=models.CharField(blank=True, max_length=50, verbose_name="teléfono"),
        ),
        migrations.AlterField(
            model_name="importarcoretercero",
            name="es_cliente",
            field=models.BooleanField(
                blank=True, null=True, verbose_name="es cliente"
            ),
        ),
        migrations.AlterField(
            model_name="importarcoretercero",
            name="es_proveedor",
            field=models.BooleanField(
                blank=True, null=True, verbose_name="es proveedor"
            ),
        ),
    ]
