# Generated manually — CreateUpdateMixin incluye campo activo.
# 0063 ya crea el campo activo; esta migración queda como no-op para BDs nuevas.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0063_config_conceptos_venta_empresa"),
    ]

    operations = []
