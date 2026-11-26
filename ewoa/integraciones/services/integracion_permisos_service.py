"""
Alcances OAuth-like de credencial y permisos Django del usuario de integración.
"""

from __future__ import annotations

from ewoa.integraciones.constants import (
    OPERACION_DOCUMENTOS_CREAR,
    OPERACION_PRODUCTOS_CREAR,
    OPERACION_RECIBOS_CAJA_CREAR,
    OPERACION_TERCEROS_CREAR,
    SCOPE_DOCUMENTOS_CREAR,
    SCOPE_DOCUMENTOS_LEER,
    SCOPE_MENSAJES_LEER,
    SCOPE_PRODUCTOS_CREAR,
    SCOPE_PRODUCTOS_LEER,
    SCOPE_RECIBOS_CAJA_CREAR,
    SCOPE_RECIBOS_CAJA_LEER,
    SCOPE_TERCEROS_CREAR,
    SCOPE_TERCEROS_LEER,
)
from ewoa.integraciones.errors.errores_integracion import IntegracionPermisoError
from ewoa.integraciones.models.cliente import IntegracionCliente

_DESCRIPCION_SCOPE: dict[str, str] = {
    SCOPE_DOCUMENTOS_CREAR: "crear documentos (entrada push)",
    SCOPE_DOCUMENTOS_LEER: "consultar documentos (salida GET)",
    SCOPE_TERCEROS_CREAR: "crear terceros (entrada push)",
    SCOPE_TERCEROS_LEER: "consultar terceros (salida GET)",
    SCOPE_PRODUCTOS_CREAR: "crear productos (entrada push)",
    SCOPE_PRODUCTOS_LEER: "consultar productos (salida GET)",
    SCOPE_RECIBOS_CAJA_CREAR: "crear recibos de caja CxC (entrada push)",
    SCOPE_RECIBOS_CAJA_LEER: "consultar recibos de caja (salida GET)",
    SCOPE_MENSAJES_LEER: "consultar estado de mensajes",
}

_PERMISOS_ERP_POR_OPERACION: dict[str, tuple[str, ...]] = {
    OPERACION_DOCUMENTOS_CREAR: ("inventory.add_documento",),
    OPERACION_TERCEROS_CREAR: ("common.add_tercero",),
    OPERACION_PRODUCTOS_CREAR: ("inventory.add_producto",),
    OPERACION_RECIBOS_CAJA_CREAR: ("cxc.add_recibocaja",),
}

_DESCRIPCION_PERMISO_ERP: dict[str, str] = {
    "inventory.add_documento": "crear documentos de inventario",
    "common.add_tercero": "crear terceros",
    "inventory.add_producto": "crear productos",
    "cxc.add_recibocaja": "crear recibos de caja CxC",
}


def descripcion_scope(scope: str) -> str:
    return _DESCRIPCION_SCOPE.get(scope, scope)


def error_scope_credencial_faltante(
    cliente: IntegracionCliente,
    scope_requerido: str,
) -> IntegracionPermisoError:
    asignados = " ".join(sorted(cliente.scopes_conjunto()))
    desc = descripcion_scope(scope_requerido)
    mensaje = (
        "No tiene permisos para esta operación de integración. "
        f"La credencial no incluye el alcance requerido '{scope_requerido}' "
        f"({desc}). "
        f"Alcances configurados: {asignados or '(ninguno)'}. "
        "Pida al administrador Oceanic que agregue ese scope en la credencial "
        "de integración (panel admin o PATCH cliente)."
    )
    return IntegracionPermisoError(
        mensaje,
        code="INTEGRACION_SCOPE",
        scope_requerido=scope_requerido,
        scopes_asignados=asignados,
    )


def permisos_erp_faltantes_para_operacion(user, operacion: str) -> list[str]:
    requeridos = _PERMISOS_ERP_POR_OPERACION.get(operacion, ())
    if not user or not getattr(user, "is_authenticated", False):
        return list(requeridos)
    return [p for p in requeridos if not user.has_perm(p)]


def asegurar_permisos_usuario_integracion(user, operacion: str) -> None:
    faltantes = permisos_erp_faltantes_para_operacion(user, operacion)
    if not faltantes:
        return
    uid = getattr(user, "pk", None)
    etiquetas = [f"{p} ({_DESCRIPCION_PERMISO_ERP.get(p, p)})" for p in faltantes]
    mensaje = (
        f"El usuario de integración (id={uid}) no tiene permisos ERP para "
        f"la operación '{operacion}': {', '.join(etiquetas)}. "
        "Asigne esos permisos en el tenant o configure "
        "integracion_usuario_servicio / usuario_integracion_id en la credencial."
    )
    raise IntegracionPermisoError(
        mensaje,
        code="INTEGRACION_PERMISO_USUARIO",
        permisos_erp_requeridos=list(faltantes),
        usuario_integracion_id=int(uid) if uid is not None else None,
    )
