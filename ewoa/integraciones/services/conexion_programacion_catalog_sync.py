"""
Índice catálogo: empresas con al menos una conexión programada.
"""

from __future__ import annotations

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.integraciones.models.conexion import IntegracionConexion
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa


def set_integraciones_conexiones_programadas_activo(
    empresa_id: int,
    activo: bool,
) -> None:
    SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).update(
        integraciones_conexiones_programadas_activo=activo,
    )


def reindex_programacion_conexiones_catalogo(empresa_id: int) -> None:
    """
    Recalcula flag en catálogo según conexiones del tenant.
    """
    try:
        db_alias = alias_bd_empresa(empresa_id)
    except Exception:  # pylint: disable=broad-except
        set_integraciones_conexiones_programadas_activo(empresa_id, False)
        return
    hay = (
        IntegracionConexion.objects.using(db_alias)
        .filter(
            activo=True,
            programacion_habilitada=True,
        )
        .exists()
    )
    set_integraciones_conexiones_programadas_activo(empresa_id, hay)
