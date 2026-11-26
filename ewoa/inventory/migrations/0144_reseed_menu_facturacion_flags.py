# Reaplica seeds de 0121 (idempotente): tenants donde 0121 corrió sin filas.

from django.db import migrations

SQL_SEED = """
UPDATE inp_tipo_documento
SET mostrar_en_transacciones_facturacion = TRUE
WHERE UPPER(TRIM(codigo)) IN ('FEP', 'NCV', 'NDV', 'FCP', 'DS');

UPDATE inp_tipo_documento
SET mostrar_en_accesos_rapidos_facturacion = TRUE
WHERE UPPER(TRIM(codigo)) IN ('FEP', 'FCP');
"""


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0143_sep_det_descuento_opcional"),
    ]

    operations = [
        migrations.RunSQL(
            sql=SQL_SEED,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
