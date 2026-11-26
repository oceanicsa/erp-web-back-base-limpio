"""
Garantiza vista_resumen_folios en tenants donde faltó aplicar 0030/0031.

Idempotente: solo crea si la vista no existe (no reemplaza definición distinta).
"""

from django.db import migrations


_FORWARD_SQL = """
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM information_schema.views
        WHERE table_schema = current_schema()
          AND table_name = 'vista_resumen_folios'
    ) THEN
        EXECUTE $create_view$
        CREATE VIEW vista_resumen_folios AS
        SELECT
            if_t.id AS inc_folio_id,
            if_t.folios_adquiridos,
            (
                (
                    SELECT COUNT(*)
                    FROM inm_documento_electronico
                    WHERE inc_folio_id = if_t.id
                )
                +
                (
                    SELECT COUNT(*)
                    FROM inm_documento_electr_evento
                    WHERE inc_folio_id = if_t.id
                )
            )::BIGINT AS folios_usados
        FROM inc_folio if_t
        $create_view$;
    END IF;
END $$;
"""

_REVERSE_SQL = "DROP VIEW IF EXISTS vista_resumen_folios;"


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0137_facturacion_masiva_permitir_repetir_periodo"),
    ]

    operations = [
        migrations.RunSQL(sql=_FORWARD_SQL, reverse_sql=_REVERSE_SQL),
    ]
