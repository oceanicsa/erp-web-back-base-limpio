# Une la rama de merge (0039) con 0040_alter_documentoauditoria_accion_choices.
# 0040 dependía solo de 0033, generando dos hojas en el grafo.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0039_merge_20260326_1001"),
        ("inventory", "0040_alter_documentoauditoria_accion_choices"),
    ]

    operations = []
