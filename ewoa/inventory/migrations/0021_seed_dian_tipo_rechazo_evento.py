# Catálogo DianTipoRechazoEvento: datos solo desde admin (catalog_sync → tenant).

from django.db import migrations


def seed_tipos_rechazo(apps, schema_editor):
    """Sin seed en ERP: el catálogo se replica desde administración."""
    pass


def reverse_seed(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0020_evento_documento_electronico"),
    ]

    operations = [
        migrations.RunPython(seed_tipos_rechazo, reverse_seed),
    ]
