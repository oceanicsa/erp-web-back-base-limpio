# Merge leaves tras integrar puente contable + activos fijos + indicadores.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0031_plandecuentas_view_indicadorescontables_permission"),
        ("contabilidad", "0035_merge_20260716_1423"),
        ("contabilidad", "0035_rename_regla_depreciacion_to_ctm_tipo_activo_fijo"),
    ]

    operations = []
