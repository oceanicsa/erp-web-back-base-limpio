"""Helpers públicos de errores para OceanicIA."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from rest_framework.exceptions import APIException, ValidationError

if TYPE_CHECKING:
    from ewoa.inventory.errors.errores_producto import ProductoCreateError

from ewoa.ia.errors import IaAccionNoEjecutableError

_FK_FIELD_HINTS: dict[str, str] = {
    "tarifa_iva": (
        "Indícame el porcentaje de IVA del producto "
        "(por ejemplo 5 % o 19 %) y lo busco en el catálogo."
    ),
    "tarifa_inc": (
        "La tarifa INC indicada no está en el catálogo. "
        "Indícame otra tarifa disponible y continuamos."
    ),
    "unidad_medida": (
        "La unidad de medida indicada no está en el catálogo. "
        "Indícame otra unidad y continuamos."
    ),
    "docType": (
        "Para crear el tercero, indícame el número de identificación "
        "y el ERP determinará el resto automáticamente."
    ),
    "tipo_identificacion": (
        "Para crear el tercero, indícame el número de identificación "
        "y el ERP determinará el resto automáticamente."
    ),
    "ciudad": "No encontré esa ciudad. Indícame otra y continuamos.",
    "tipo_de_documento": (
        "El tipo de documento indicado no está configurado en esta empresa. "
        "Indícame otro tipo disponible."
    ),
    "tercero": (
        "No encontré un tercero con esa identificación o nombre. "
        "Verifica el dato o indícame otro."
    ),
    "producto": (
        "No encontré ese producto. Verifica el código o descripción " "e indícame otro."
    ),
    "bodega": ("No encontré esa bodega en la empresa. Indícame otra bodega activa."),
    "numero_item": (
        "Los ítems tienen numeración duplicada. "
        "No envíes numero_item: el ERP los numerará automáticamente."
    ),
}

_INVALID_PK_RE = re.compile(
    r'clave primaria\s*["\']?([^"\']+)["\']?\s*inv[aá]lid',
    re.IGNORECASE,
)


def detalle_tecnico_sql(exc: BaseException) -> str:
    """Detalle técnico para auditoría (no mostrar al usuario final)."""
    return str(exc).strip()[:2000]


def mensaje_error_sql_esquema(
    exc: BaseException,
    *,
    pregunta: str = "",
    sql: str = "",
) -> str:
    """Mensaje amigable para el chat cuando falla una consulta SQL interna."""
    del sql  # reservado para futuras heurísticas; no exponer SQL al usuario
    detalle_lower = str(exc).strip().lower()
    pregunta_lower = (pregunta or "").lower()

    if "syntax error" in detalle_lower and "union" in detalle_lower:
        return (
            "No pude completar la consulta interna por un error de sintaxis. "
            "Intenta reformular tu solicitud o repítela en unos segundos."
        )

    if "does not exist" in detalle_lower or "no existe" in detalle_lower:
        if any(
            k in pregunta_lower
            for k in ("tercero", "cliente", "proveedor", "nit", "cedula", "cédula")
        ):
            return (
                "Para continuar con la creación del tercero, vamos a verificar "
                "los tipos de identificación configurados. Intenta de nuevo en "
                "unos segundos o indícame si deseas ayuda para configurarlos."
            )
        if any(k in pregunta_lower for k in ("producto", "iva", "tarifa")):
            return (
                "Para completar tu solicitud, indícame el porcentaje de IVA "
                "o el nombre del producto e intentamos de nuevo."
            )
        return (
            "Hubo un inconveniente al consultar los datos. "
            "Intenta de nuevo en unos segundos; si continúa, contacta soporte."
        )

    return (
        "Hubo un inconveniente al consultar los datos. "
        "Intenta de nuevo en unos segundos; si continúa, contacta soporte."
    )


def _hint_fk(field: str, raw_message: str) -> str | None:
    hint = _FK_FIELD_HINTS.get(field)
    if hint:
        return hint
    if _INVALID_PK_RE.search(raw_message):
        return (
            f"El valor enviado en «{field}» no corresponde a un registro existente. "
            "Resuelve el ID con una consulta al catálogo antes de crear."
        )
    if "numero_item" in raw_message.lower() and "único" in raw_message.lower():
        return _FK_FIELD_HINTS["numero_item"]
    return None


def _format_validation_detail(field: str, msgs: Any) -> list[str]:
    lines: list[str] = []
    if isinstance(msgs, dict):
        for subfield, submsgs in msgs.items():
            nested_field = f"{field}.{subfield}" if field else str(subfield)
            lines.extend(_format_validation_detail(nested_field, submsgs))
        return lines
    if isinstance(msgs, (list, tuple)):
        for msg in msgs:
            raw = str(msg)
            hint = _hint_fk(field, raw)
            lines.append(f"- {field}: {hint or raw}" if field else f"- {hint or raw}")
        return lines
    raw = str(msgs)
    hint = _hint_fk(field, raw)
    lines.append(f"- {field}: {hint or raw}" if field else f"- {hint or raw}")
    return lines


def _extraer_mensaje_error_api(exc: APIException) -> str:
    detail = exc.detail
    if isinstance(detail, dict):
        errors = detail.get("errors") or []
        if errors and isinstance(errors[0], dict):
            msg = errors[0].get("message")
            if msg:
                return str(msg).strip()
        message = detail.get("message")
        if message:
            return str(message).strip()
    return str(detail).strip()


def _mensaje_resolucion_o_consecutivo(
    exc: BaseException,
    *,
    tipo_codigo: str = "",
    bodega_nombre: str = "",
) -> str | None:
    """Mensaje proactivo para errores FEP / consecutivo / resolución de facturación."""
    from ewoa.inventory.errors.errores_consecutivo import (
        ConsecutivoCreateError,
        ConsecutivoFueraDeRangoError,
        ConsecutivoNoExisteError,
        ConsecutivoResolucionVencidaError,
    )
    from ewoa.inventory.errors.errores_documento import (
        DocumentoCreateError,
        DocumentoNoResolucionError,
    )

    tipo = (tipo_codigo or "").strip() or "este tipo de documento"
    bodega = (bodega_nombre or "").strip() or "la bodega indicada"
    contexto = f"para el tipo {tipo} y bodega {bodega}"

    if isinstance(exc, ConsecutivoNoExisteError):
        return (
            f"No hay consecutivo configurado {contexto}. "
            "Configúralo en el ERP e intentamos de nuevo."
        )

    if isinstance(exc, ConsecutivoResolucionVencidaError):
        return (
            f"La resolución de facturación {contexto} no está vigente. "
            "Actualízala en el ERP e intentamos de nuevo."
        )

    if isinstance(exc, ConsecutivoFueraDeRangoError):
        return (
            f"El consecutivo de facturación {contexto} está fuera del rango "
            "de la resolución. Revisa la configuración en el ERP e intentamos de nuevo."
        )

    if isinstance(exc, ConsecutivoCreateError):
        msg = _extraer_mensaje_error_api(exc).lower()
        if "resolución" in msg or "resolucion" in msg:
            return (
                f"No hay resolución de facturación configurada {contexto}. "
                "Configúrala en el ERP e intentamos de nuevo."
            )
        if "consecutivo" in msg:
            return (
                f"No hay consecutivo configurado {contexto}. "
                "Configúralo en el ERP e intentamos de nuevo."
            )

    if isinstance(exc, DocumentoNoResolucionError):
        return (
            f"No hay resolución de facturación vigente {contexto}. "
            "Configúrala en el ERP e intentamos de nuevo."
        )

    if isinstance(exc, DocumentoCreateError):
        msg = _extraer_mensaje_error_api(exc).lower()
        if "consecutivo" in msg or "resolución" in msg or "resolucion" in msg:
            return (
                f"No se pudo asignar el consecutivo {contexto}. "
                "Revisa la configuración de consecutivos y resolución en el ERP "
                "e intentamos de nuevo."
            )

    texto = str(exc).lower()
    if "resolución de facturación" in texto or "resolucion de facturacion" in texto:
        return (
            f"No hay resolución de facturación configurada {contexto}. "
            "Configúrala en el ERP e intentamos de nuevo."
        )
    if "consecutivo no configurado" in texto or "no existe consecutivo" in texto:
        return (
            f"No hay consecutivo configurado {contexto}. "
            "Configúralo en el ERP e intentamos de nuevo."
        )
    if "resolución de facturación vencida" in texto or (
        "resolucion de facturacion" in texto and "vencida" in texto
    ):
        return (
            f"La resolución de facturación {contexto} no está vigente. "
            "Actualízala en el ERP e intentamos de nuevo."
        )

    return None


_MENSAJE_ERROR_INTERNO_PRODUCTO = (
    "No pudimos crear el producto con los datos enviados. "
    "Revisa el IVA (por ejemplo 5 % o 19 %) y el precio si lo indicaste; "
    "vuelve a confirmar."
)


def _mensaje_parece_tecnico(msg: str) -> bool:
    lower = msg.lower()
    return (
        "not supported between instances" in lower
        or "typeerror" in lower
        or "object is not" in lower
    )


def _mensaje_desde_producto_create(exc: "ProductoCreateError") -> str:
    detail = exc.detail
    if isinstance(detail, dict):
        errors = detail.get("errors") or []
        if errors and isinstance(errors[0], dict):
            msg = str(errors[0].get("message") or "").strip()
            if msg and not _mensaje_parece_tecnico(msg):
                return msg
    return _MENSAJE_ERROR_INTERNO_PRODUCTO


def _linea_sin_prefijo_campo(linea: str) -> str:
    """Quita el prefijo '- campo: ' de una línea de validación."""
    if linea.startswith("- "):
        contenido = linea[2:]
        if ": " in contenido:
            return contenido.split(": ", 1)[1]
    return linea


def mensaje_desde_exc(
    exc: BaseException,
    *,
    tipo_documento_codigo: str = "",
    bodega_nombre: str = "",
) -> str:
    """Extrae mensaje usable para el chat desde errores de API/services."""
    amigable = _mensaje_resolucion_o_consecutivo(
        exc,
        tipo_codigo=tipo_documento_codigo,
        bodega_nombre=bodega_nombre,
    )
    if amigable:
        return amigable

    if isinstance(exc, IaAccionNoEjecutableError):
        return str(getattr(exc, "motivo", "") or exc)

    from ewoa.inventory.errors.errores_producto import ProductoCreateError

    if isinstance(exc, ProductoCreateError):
        return _mensaje_desde_producto_create(exc)

    if isinstance(exc, APIException):
        detail = exc.detail
        if isinstance(detail, dict):
            if detail.get("message"):
                errors = detail.get("errors") or []
                parts = [str(detail["message"])]
                for err in errors[:5]:
                    if isinstance(err, dict) and err.get("message"):
                        field = err.get("field") or err.get("campo")
                        msg = str(err["message"])
                        if field == "creacion" and _mensaje_parece_tecnico(msg):
                            parts.append(_MENSAJE_ERROR_INTERNO_PRODUCTO)
                            continue
                        hint = _hint_fk(str(field), msg) if field else None
                        texto = hint or msg
                        if field and field != "creacion":
                            parts.append(f"- {field}: {texto}")
                        else:
                            parts.append(f"- {texto}")
                solucion = detail.get("solucion")
                if solucion and len(parts) == 1:
                    parts.append(str(solucion))
                return "\n".join(parts)
            lines = []
            for field, msgs in detail.items():
                lines.extend(_format_validation_detail(str(field), msgs))
            if lines:
                if len(lines) == 1:
                    return _linea_sin_prefijo_campo(lines[0])
                return (
                    "Para completar la solicitud, revisemos estos datos:\n"
                    + "\n".join(lines[:12])
                )
        if isinstance(detail, list):
            return "Para completar la solicitud, revisemos estos datos: " + "; ".join(
                map(str, detail[:8])
            )
        return str(detail)

    if isinstance(exc, ValidationError):
        return mensaje_desde_exc(APIException(detail=getattr(exc, "detail", str(exc))))

    return str(exc)
