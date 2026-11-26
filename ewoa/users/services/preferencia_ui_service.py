"""Persistencia de preferencias de UI por usuario."""

from __future__ import annotations

from typing import Any

from ewoa.users.models import UsuarioPreferenciaUi

CLAVES_PERMITIDAS = frozenset(
    {
        "historial_documentos",
        "pago_domicilio",
        "columnas_tabla",
        "soporte_ia_fab",
        "dashboard_vista",
        "factura_compra_detalle_tab",
    }
)

TABS_FACTURA_COMPRA_DETALLE = frozenset(
    {"productos", "gastos", "activos_fijos"}
)

VISTAS_DASHBOARD = frozenset({"classic", "3d"})

MAX_TABLAS_COLUMNAS = 200
MAX_COLUMNAS_POR_TABLA = 100
MAX_TABLA_ID_LEN = 100
MAX_COLUMNA_KEY_LEN = 100

ESTADOS_HISTORIAL = frozenset(
    {
        "pagadas",
        "todas",
        "sin_pago",
        "sin_enviar",
        "por_correo",
        "pago_en_linea",
    }
)
ORDENES_HISTORIAL = frozenset(
    {
        "reciente",
        "antiguo",
        "mayor_valor",
        "menor_valor",
        "numero_asc",
        "numero_desc",
    }
)


class PreferenciaUiError(ValueError):
    """Error de validación de preferencia UI."""


def validar_clave(clave: str) -> str:
    clave_norm = (clave or "").strip()
    if clave_norm not in CLAVES_PERMITIDAS:
        raise PreferenciaUiError("Clave de preferencia no soportada.")
    return clave_norm


def validar_valor_historial_documentos(valor: Any) -> dict[str, Any]:
    if not isinstance(valor, dict):
        raise PreferenciaUiError("El valor de la preferencia debe ser un objeto.")
    estado = valor.get("estado")
    orden = valor.get("orden")
    forma_pago_id = valor.get("forma_pago_id", None)
    if estado not in ESTADOS_HISTORIAL:
        raise PreferenciaUiError("Estado de historial inválido.")
    if orden not in ORDENES_HISTORIAL:
        raise PreferenciaUiError("Orden de historial inválido.")
    if forma_pago_id is not None:
        try:
            forma_pago_id = int(forma_pago_id)
        except (TypeError, ValueError) as exc:
            raise PreferenciaUiError("forma_pago_id inválido.") from exc
        if forma_pago_id <= 0:
            raise PreferenciaUiError("forma_pago_id inválido.")
    return {
        "estado": estado,
        "forma_pago_id": forma_pago_id,
        "orden": orden,
    }


def validar_valor_pago_domicilio(valor: Any) -> dict[str, Any]:
    if not isinstance(valor, dict):
        raise PreferenciaUiError("El valor de la preferencia debe ser un objeto.")
    activo = valor.get("activo")
    if not isinstance(activo, bool):
        raise PreferenciaUiError("activo de pago domicilio inválido.")
    return {"activo": activo}


def validar_valor_factura_compra_detalle_tab(valor: Any) -> dict[str, Any]:
    if not isinstance(valor, dict):
        raise PreferenciaUiError("El valor de la preferencia debe ser un objeto.")
    tab = valor.get("tab")
    if tab not in TABS_FACTURA_COMPRA_DETALLE:
        raise PreferenciaUiError("Pestaña de detalle de factura compra inválida.")
    return {"tab": tab}


def validar_valor_dashboard_vista(valor: Any) -> dict[str, Any]:
    if not isinstance(valor, dict):
        raise PreferenciaUiError("El valor de la preferencia debe ser un objeto.")
    vista = valor.get("vista")
    if vista not in VISTAS_DASHBOARD:
        raise PreferenciaUiError("Vista de dashboard inválida.")
    return {"vista": vista}


def validar_valor_soporte_ia_fab(valor: Any) -> dict[str, Any]:
    if not isinstance(valor, dict):
        raise PreferenciaUiError("El valor de la preferencia debe ser un objeto.")
    anclado = valor.get("anclado")
    if not isinstance(anclado, bool):
        raise PreferenciaUiError("anclado de soporte IA inválido.")
    return {"anclado": anclado}


def validar_valor_columnas_tabla(valor: Any) -> dict[str, Any]:
    if not isinstance(valor, dict):
        raise PreferenciaUiError("El valor de la preferencia debe ser un objeto.")
    if len(valor) > MAX_TABLAS_COLUMNAS:
        raise PreferenciaUiError("Demasiadas tablas en la preferencia.")

    resultado: dict[str, list[str]] = {}
    for tabla_id, columnas in valor.items():
        if not isinstance(tabla_id, str) or not tabla_id.strip():
            raise PreferenciaUiError("Identificador de tabla inválido.")
        tabla_norm = tabla_id.strip()
        if len(tabla_norm) > MAX_TABLA_ID_LEN:
            raise PreferenciaUiError("Identificador de tabla demasiado largo.")
        if not isinstance(columnas, list):
            raise PreferenciaUiError("Las columnas de cada tabla deben ser una lista.")
        if len(columnas) > MAX_COLUMNAS_POR_TABLA:
            raise PreferenciaUiError("Demasiadas columnas en una tabla.")

        keys: list[str] = []
        vistos: set[str] = set()
        for col in columnas:
            if not isinstance(col, str) or not col.strip():
                raise PreferenciaUiError("Clave de columna inválida.")
            col_norm = col.strip()
            if len(col_norm) > MAX_COLUMNA_KEY_LEN:
                raise PreferenciaUiError("Clave de columna demasiado larga.")
            if col_norm in vistos:
                continue
            vistos.add(col_norm)
            keys.append(col_norm)
        resultado[tabla_norm] = keys
    return resultado


def validar_valor(clave: str, valor: Any) -> dict[str, Any]:
    if clave == "historial_documentos":
        return validar_valor_historial_documentos(valor)
    if clave == "pago_domicilio":
        return validar_valor_pago_domicilio(valor)
    if clave == "columnas_tabla":
        return validar_valor_columnas_tabla(valor)
    if clave == "soporte_ia_fab":
        return validar_valor_soporte_ia_fab(valor)
    if clave == "dashboard_vista":
        return validar_valor_dashboard_vista(valor)
    if clave == "factura_compra_detalle_tab":
        return validar_valor_factura_compra_detalle_tab(valor)
    raise PreferenciaUiError("Clave de preferencia no soportada.")


def obtener_preferencia(usuario, clave: str) -> dict[str, Any] | None:
    clave_norm = validar_clave(clave)
    row = UsuarioPreferenciaUi.objects.filter(usuario=usuario, clave=clave_norm).first()
    if row is None:
        return None
    return row.valor if isinstance(row.valor, dict) else None


def guardar_preferencia(usuario, clave: str, valor: Any) -> dict[str, Any]:
    clave_norm = validar_clave(clave)
    valor_norm = validar_valor(clave_norm, valor)
    row, _created = UsuarioPreferenciaUi.objects.update_or_create(
        usuario=usuario,
        clave=clave_norm,
        defaults={"valor": valor_norm},
    )
    return row.valor
