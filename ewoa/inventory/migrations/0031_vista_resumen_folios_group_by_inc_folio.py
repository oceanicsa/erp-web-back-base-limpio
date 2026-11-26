# Migración: vista resumen folios agrupada por inc_folio.id

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0030_inc_folio_fk_y_vista_resumen_folios"),
    ]

    operations = [
        migrations.RunSQL(
            sql="DROP VIEW IF EXISTS vista_resumen_folios;",
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            sql="""
            CREATE VIEW vista_resumen_folios AS
            SELECT
                if_t.id AS inc_folio_id,
                if_t.folios_adquiridos,
                (
                    (SELECT COUNT(*) FROM inm_documento_electronico WHERE inc_folio_id = if_t.id)
                    +
                    (SELECT COUNT(*) FROM inm_documento_electr_evento WHERE inc_folio_id = if_t.id)
                )::BIGINT AS folios_usados
            FROM inc_folio if_t;
            """,
            reverse_sql="""
            DROP VIEW IF EXISTS vista_resumen_folios;
            CREATE VIEW vista_resumen_folios AS
            SELECT
                (
                    (SELECT COUNT(*) FROM inm_documento_electronico WHERE inc_folio_id IS NOT NULL)
                    +
                    (SELECT COUNT(*) FROM inm_documento_electr_evento WHERE inc_folio_id IS NOT NULL)
                )::BIGINT AS folios_usados,
                (SELECT COALESCE(SUM(folios_adquiridos), 0) FROM inc_folio)::BIGINT AS folios_adquiridos;
            """,
        ),
    ]
