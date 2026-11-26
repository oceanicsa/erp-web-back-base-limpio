# Generated manually

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0006_alter_incfolio_id"),
        ("inventory", "0029_rename_inm_doc_ele_documen_idx_inm_documen_documen_c1fefa_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="documentoelectronico",
            name="inc_folio",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.RESTRICT,
                related_name="documentos_electronicos",
                to="core.incfolio",
            ),
        ),
        migrations.AddField(
            model_name="documentoelectronicoevento",
            name="inc_folio",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.RESTRICT,
                related_name="eventos_documento_electronico",
                to="core.incfolio",
            ),
        ),
        migrations.RunSQL(
            sql="""
            CREATE VIEW vista_resumen_folios AS
            SELECT
                (
                    (SELECT COUNT(*) FROM inm_documento_electronico WHERE inc_folio_id IS NOT NULL)
                    +
                    (SELECT COUNT(*) FROM inm_documento_electr_evento WHERE inc_folio_id IS NOT NULL)
                )::BIGINT AS folios_usados,
                (SELECT COALESCE(SUM(folios_adquiridos), 0) FROM inc_folio)::BIGINT AS folios_adquiridos;
            """,
            reverse_sql="DROP VIEW IF EXISTS vista_resumen_folios;",
        ),
    ]
