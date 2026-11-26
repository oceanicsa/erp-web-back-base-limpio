from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0023_alter_importarsaldoscontabilidad_naturaleza"),
    ]

    operations = [
        migrations.AddField(
            model_name="importarcarteracxc",
            name="fecha_factura",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="importarcarteracxp",
            name="fecha_factura",
            field=models.DateField(blank=True, null=True),
        ),
    ]
