"""NOM/PRV/PAR para tenants con módulo Contabilidad."""

from django.db import migrations


def _tabla_tipos_comprobante_lista(connection) -> bool:
    tablas = set(connection.introspection.table_names())
    return "ctp_tipo_comprobante" in tablas


def sembrar_tipos_nomina_si_plan_contabilidad(apps, schema_editor):
    connection = schema_editor.connection
    if not _tabla_tipos_comprobante_lista(connection):
        return

    from ewoa.contabilidad.services.tipo_comprobante_cxc_cxp_seed_service import (
        empresa_id_desde_db_alias,
    )
    from ewoa.contabilidad.services.tipo_comprobante_nomina_seed_service import (
        asegurar_tipos_comprobante_nomina,
    )
    from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad

    empresa_id = empresa_id_desde_db_alias(connection)
    if empresa_id is None:
        return
    if not empresa_tiene_modulo_contabilidad(empresa_id):
        return

    asegurar_tipos_comprobante_nomina(using=connection.alias)


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0086_nomina_contabilidad"),
    ]

    operations = [
        migrations.RunPython(
            sembrar_tipos_nomina_si_plan_contabilidad,
            reverse_code=migrations.RunPython.noop,
        ),
    ]