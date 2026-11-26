# Generated manually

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
        ("inventory", "0120_tipodocumento_menu_facturacion_flags"),
    ]

    operations = [
        migrations.RunSQL(
            sql=SQL_SEED,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
