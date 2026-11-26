# Merge leaves: indicadores (0036_merge_20260716_1558) + AF depreciación (0041).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0036_merge_20260716_1558"),
        ("contabilidad", "0041_parametrizacion_asiento_depreciacion"),
    ]

    operations = []
