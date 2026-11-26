# Merge ramas paralelas 0006 (max_length vs lectura_extracto).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("ia", "0006_alter_iaconsultaauditoria_action_type_max_length"),
        ("ia", "0006_iaactiontype_lectura_extracto"),
    ]

    operations = []
