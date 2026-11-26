from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0008_importarcontabilidadplandecuentas"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="importarcontabilidadplandecuentas",
            name="activo",
        ),
    ]
