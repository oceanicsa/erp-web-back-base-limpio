# Generated manually

from django.db import migrations
from django.utils import timezone


def _activar_interfaz_contabilidad_si_plan_tiene_modulo(apps, schema_editor):
    """
    Solo tenants cuyo plan activo incluye Contabilidad (consulta admin).
    Igual criterio que contabilidad 0082_sembrar_tipos_comprobante_cxc_cxp.
    """
    connection = schema_editor.connection
    from ewoa.contabilidad.services.tipo_comprobante_cxc_cxp_seed_service import (
        empresa_id_desde_db_alias,
    )
    from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad

    empresa_id = empresa_id_desde_db_alias(connection)
    if empresa_id is None:
        return
    if not empresa_tiene_modulo_contabilidad(empresa_id):
        return

    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    TipoDocumento.objects.using(connection.alias).filter(
        modo_interfaz_contabilidad=0,
    ).update(
        modo_interfaz_contabilidad=1,
        updated_at=timezone.now(),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0134_default_interfaz_cartera_y_fep_restaurante"),
    ]

    operations = [
        migrations.RunPython(
            _activar_interfaz_contabilidad_si_plan_tiene_modulo,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
