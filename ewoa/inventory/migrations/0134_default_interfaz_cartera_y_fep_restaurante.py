# Generated manually

from django.db import migrations

SQL = """
UPDATE inp_tipo_documento
SET modo_interfaz_cxc = 1,
    updated_at = NOW()
WHERE UPPER(TRIM(codigo)) IN ('FEP', 'NCV', 'NDV')
  AND clase_documento IN (1, 2, 3);

UPDATE inp_tipo_documento
SET modo_interfaz_cxp = 1,
    updated_at = NOW()
WHERE UPPER(TRIM(codigo)) IN ('FCP', 'NCP', 'NDP')
  AND clase_documento IN (4, 5, 6);

UPDATE inp_tipo_documento td
SET mostrar_en_accesos_rapidos_facturacion = FALSE,
    updated_at = NOW()
FROM configuracion cfg
WHERE UPPER(TRIM(td.codigo)) = 'FEP'
  AND td.clase_documento = 1
  AND td.activo = TRUE
  AND cfg.configuracion = 'proceso_diario_tipo_operacion'
  AND LOWER(TRIM(COALESCE(cfg.valor_texto, ''))) = 'restaurante'
  AND EXISTS (
      SELECT 1
      FROM configuracion usa
      WHERE usa.configuracion = 'usa_proceso_diario'
        AND usa.valor_booleano = TRUE
  );
"""


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0133_merge_20261030_1131"),
    ]

    operations = [
        migrations.RunSQL(
            sql=SQL,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
