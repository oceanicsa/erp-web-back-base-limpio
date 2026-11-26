from django.db import migrations
from django.db.models import F


def rellenar_fecha_cierre(apps, schema_editor):
    Documento = apps.get_model("inventory", "Documento")
    Documento.objects.filter(fecha_cierre__isnull=True, fecha__isnull=False).update(
        fecha_cierre=F("fecha")
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0091_documentoitemrelacion_origen_protect"),
    ]

    operations = [
        migrations.RunPython(rellenar_fecha_cierre, migrations.RunPython.noop),
    ]
