# Defaults DB para columnas añadidas tras 0120 (siembra SQL directa).

from django.db import migrations

SQL = """
ALTER TABLE inp_tipo_documento
    ALTER COLUMN cab_req_propina SET DEFAULT 0,
    ALTER COLUMN compromete_inventario SET DEFAULT false,
    ALTER COLUMN mostrar_en_accesos_rapidos_facturacion SET DEFAULT false,
    ALTER COLUMN mostrar_en_transacciones_facturacion SET DEFAULT false;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0145_det_descuento_requerido_a_opcional"),
    ]

    operations = [
        migrations.RunSQL(
            sql=SQL,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
