# Placeholder: conserva el nombre de migración ya aplicada en algunas BDs empresa
# (documentos CT desplegados desde otra rama). Sin dependencias externas pendientes
# en este release; las tablas de documentos ya existen donde 0004 fue aplicada antes.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0003_tipocomprobanteconsecutivo"),
    ]

    operations = []
