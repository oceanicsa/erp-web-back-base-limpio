"""Default en BD para observación en línea de facturación masiva."""

from django.db import migrations

_OBSERVACION_DEFAULT_SQL = """
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = current_schema()
          AND table_name = 'inp_facturacion_masiva_tercero_producto'
    )
    AND EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'inp_facturacion_masiva_tercero_producto'
          AND column_name = 'observacion'
    ) THEN
        UPDATE inp_facturacion_masiva_tercero_producto
        SET observacion = ''
        WHERE observacion IS NULL;
        ALTER TABLE inp_facturacion_masiva_tercero_producto
        ALTER COLUMN observacion SET DEFAULT '';
    END IF;
END $$;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0149_facturacion_masiva_producto_detalle"),
    ]

    operations = [
        migrations.RunSQL(
            sql=_OBSERVACION_DEFAULT_SQL,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]