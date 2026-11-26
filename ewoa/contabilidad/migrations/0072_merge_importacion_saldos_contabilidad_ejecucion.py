from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        (
            "contabilidad",
            "0068_importacion_saldos_contabilidad_ejecucion",
        ),
        (
            "contabilidad",
            "0071_reabrir_borrador_impuesto_definitivo_legacy",
        ),
    ]

    operations = []
