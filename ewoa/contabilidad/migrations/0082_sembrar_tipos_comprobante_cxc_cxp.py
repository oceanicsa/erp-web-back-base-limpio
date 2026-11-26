"""RC/CE CxC/CxP para tenants con módulo Contabilidad (empresas previas al alta)."""

from django.db import migrations


def _tabla_tipos_comprobante_lista(connection) -> bool:
    tablas = set(connection.introspection.table_names())
    if "ctp_tipo_comprobante" not in tablas:
        return False
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'ctp_tipo_comprobante'
              AND column_name = 'cxc_recibo_de_caja'
            LIMIT 1
            """
        )
        return cursor.fetchone() is not None


def sembrar_tipos_cxc_cxp_si_plan_contabilidad(apps, schema_editor):
    connection = schema_editor.connection
    if not _tabla_tipos_comprobante_lista(connection):
        return

    from ewoa.contabilidad.services.tipo_comprobante_cxc_cxp_seed_service import (
        asegurar_tipos_comprobante_cxc_cxp,
        empresa_id_desde_db_alias,
    )
    from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad

    empresa_id = empresa_id_desde_db_alias(connection)
    if empresa_id is None:
        return
    if not empresa_tiene_modulo_contabilidad(empresa_id):
        return

    asegurar_tipos_comprobante_cxc_cxp(using=connection.alias)


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0081_contabilidad_ia_auditoria_origen"),
    ]

    operations = [
        migrations.RunPython(
            sembrar_tipos_cxc_cxp_si_plan_contabilidad,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
