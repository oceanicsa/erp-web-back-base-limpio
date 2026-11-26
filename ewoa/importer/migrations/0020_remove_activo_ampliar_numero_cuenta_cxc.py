# Generated manually: quitar activo del staging y ampliar numero_cuenta

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0019_importarcxcbancocaja_importarcxccuentabancariacaja"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="importarcxcbancocaja",
            name="activo",
        ),
        migrations.RemoveField(
            model_name="importarcxccuentabancariacaja",
            name="activo",
        ),
        migrations.AlterField(
            model_name="importarcxccuentabancariacaja",
            name="numero_cuenta",
            field=models.CharField(max_length=500),
        ),
    ]
