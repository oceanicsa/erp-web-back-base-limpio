"""Mensajes de auditoría de correos — copy para usuario final."""

from __future__ import annotations

import re
from typing import Any, Union

from django.db import IntegrityError

from ewoa.ia.errors.mensajes import mensaje_desde_exc
from ewoa.inventory.errors.errores_documento import DocumentoCreateError
from ewoa.inventory.models.correo_factura_compra import (
    CorreoFacturaCompraLog,
    EstadoCorreoFacturaLogChoices,
)
from ewoa.inventory.services.factura_lectura_ia_service import (
    FacturaCupoAgotadoError,
    FacturaLecturaError,
    FacturaLecturaInactivaError,
)

_MOTIVOS_DESCARTE: dict[str, str] = {
    "no_parece_factura": (
        "El correo no parece contener una factura de compra "
        "(asunto, remitente o nombre del archivo sin señales de factura)."
    ),
    "tipo_correo_excluido": (
        "No es factura de compra (nómina, extracto bancario u otro tipo de documento)."
    ),
    "sin_adjunto": "El correo no incluye ningún archivo adjunto.",
    "sin_adjunto_valido": (
        "El correo no incluye PDF ni imagen válida (PDF, JPG, PNG o WEBP)."
    ),
    "adjunto_no_valido": "El archivo adjunto no es un formato admitido para facturas.",
    "adjunto_muy_grande": "El archivo adjunto supera el tamaño máximo permitido (15 MB).",
    "formato_no_soportado": "El formato del archivo adjunto no está soportado.",
    "proveedor_no_registrado": (
        "El remitente no está registrado como proveedor en el ERP."
    ),
    "duplicado": "Ya existe una factura registrada desde este correo.",
    "error_lectura_ia": "No se pudo leer la información de la factura adjunta.",
    "error_procesamiento": "Ocurrió un problema al procesar el correo.",
}

_PATRONES_TECNICOS = re.compile(
    r"(traceback|integrityerror|runtimeerror|valueerror|nameerror|"
    r"attributeerror|keyerror|openai_api_key|modulenotfounderror|django\.|ewoa\.|"
    r"exception:|error:\s*\d{3}|file \".*\.py\"|line \d+|is not defined|"
    r"name '.*' is not defined)",
    re.IGNORECASE,
)

_FALLBACK_ERROR = (
    "No se pudo procesar la factura del correo. "
    "Verifique el archivo adjunto e intente reenviarlo."
)


def _prefijo_adjunto(adjunto_nombre: str, mensaje: str) -> str:
    nombre = (adjunto_nombre or "").strip()
    if not nombre:
        return mensaje
    if nombre.lower() in mensaje.lower():
        return mensaje
    return f"«{nombre}»: {mensaje}"


def es_detalle_tecnico(texto: str) -> bool:
    """True si el texto parece error técnico (legacy en BD)."""
    limpio = (texto or "").strip()
    if not limpio:
        return False
    if _PATRONES_TECNICOS.search(limpio):
        return True
    if len(limpio) > 280 and (" " in limpio):
        return True
    return False


def _adaptar_mensaje_api(mensaje: str) -> str:
    """Quita tono de chat IA; mantiene sustancia para auditoría."""
    texto = (mensaje or "").strip()
    if not texto:
        return _FALLBACK_ERROR
    reemplazos = (
        ("Indícame ", "Revise "),
        ("indícame ", "revise "),
        ("e intentamos de nuevo.", "e intente reenviar el correo."),
        ("e intentamos de nuevo", "e intente reenviar el correo"),
        ("Para completar la solicitud, revisemos estos datos:", "Revise estos datos:"),
    )
    for origen, destino in reemplazos:
        texto = texto.replace(origen, destino)
    return texto


def mensaje_descarte(motivo: str, *, adjunto_nombre: str = "") -> str:
    codigo = (motivo or "").strip()
    base = _MOTIVOS_DESCARTE.get(codigo, "Motivo de descarte no identificado.")
    return _prefijo_adjunto(adjunto_nombre, base)


def mensaje_desde_texto_tecnico(texto: str, *, adjunto_nombre: str = "") -> str:
    """Traduce error_detalle legacy (str(exc)) a copy de usuario."""
    raw = (texto or "").strip()
    if not raw:
        return _prefijo_adjunto(adjunto_nombre, _FALLBACK_ERROR)
    if not es_detalle_tecnico(raw):
        return _prefijo_adjunto(adjunto_nombre, raw)

    lower = raw.lower()

    if "pdf" in lower and ("vacío" in lower or "vacio" in lower):
        return _prefijo_adjunto(
            adjunto_nombre, "El archivo PDF está vacío o no tiene contenido legible."
        )
    if "pdf" in lower and (
        "dañado" in lower or "danado" in lower or "inválido" in lower
    ):
        return _prefijo_adjunto(
            adjunto_nombre, "El archivo no es un PDF válido o está dañado."
        )
    if "contraseña" in lower or "protegido" in lower:
        return _prefijo_adjunto(
            adjunto_nombre,
            "El PDF está protegido con contraseña. Envíe una versión sin protección.",
        )
    if "supera el tamaño máximo" in lower or "supera el tamano maximo" in lower:
        return _prefijo_adjunto(
            adjunto_nombre,
            "El archivo adjunto supera el tamaño máximo permitido (15 MB).",
        )
    if "tipo de documento factura compra activo" in lower:
        return (
            "No hay tipo de documento de factura compra activo. "
            "Configúrelo en el ERP."
        )
    if "openai_api_key" in lower or "openai no está instalado" in lower:
        return (
            "El servicio de lectura de facturas no está disponible. "
            "Contacte al administrador."
        )
    if "superusuario activo" in lower:
        return "No hay usuario del sistema para registrar la factura. Contacte soporte."
    if (
        "integrityerror" in lower
        or "duplicate key" in lower
        or "unique constraint" in lower
    ):
        return "Ya existe una factura registrada desde este correo."
    if "límite mensual" in lower or "limite mensual" in lower:
        return raw
    if "lectura de facturas con ia no está habilitada" in lower:
        return "La lectura automática de facturas no está activa para su empresa."
    if "rate limit" in lower or "429" in lower:
        return (
            "El servicio de lectura está temporalmente saturado. "
            "Intente reenviar el correo más tarde."
        )
    if "timeout" in lower or "timed out" in lower:
        return (
            "La lectura de la factura tardó demasiado. "
            "Intente con un archivo más liviano o reenvíe el correo."
        )
    if "consecutivo" in lower:
        return (
            "No se pudo asignar consecutivo a la factura. "
            "Revise la configuración de consecutivos en el ERP."
        )
    if "resolución" in lower or "resolucion" in lower:
        return (
            "No hay resolución de facturación vigente configurada. "
            "Revise la configuración en el ERP."
        )
    if "configuraciongeneral" in lower or "configuración general" in lower:
        return _prefijo_adjunto(
            adjunto_nombre,
            "Hay un problema de configuración en el sistema. Contacte a soporte técnico.",
        )
    if "is not defined" in lower or "nameerror" in lower:
        return _prefijo_adjunto(
            adjunto_nombre,
            "Ocurrió un error interno al procesar la factura. "
            "Contacte al administrador o reintente más tarde.",
        )

    return _prefijo_adjunto(adjunto_nombre, _FALLBACK_ERROR)


def mensaje_error_procesamiento(
    exc: BaseException,
    *,
    adjunto_nombre: str = "",
) -> str:
    """Convierte excepción a mensaje entendible para usuario final."""
    if isinstance(exc, FacturaLecturaError):
        return _prefijo_adjunto(adjunto_nombre, exc.mensaje)

    if isinstance(exc, FacturaCupoAgotadoError):
        return str(exc)

    if isinstance(exc, FacturaLecturaInactivaError):
        return "La lectura automática de facturas no está activa para su empresa."

    if isinstance(exc, ValueError):
        texto = str(exc).strip()
        lower = texto.lower()
        if "supera el tamaño máximo" in lower:
            return _prefijo_adjunto(
                adjunto_nombre,
                "El archivo adjunto supera el tamaño máximo permitido (15 MB).",
            )
        if "tipo de documento factura compra activo" in lower:
            return (
                "No hay tipo de documento de factura compra activo. "
                "Configúrelo en el ERP."
            )
        return _prefijo_adjunto(adjunto_nombre, texto)

    if isinstance(exc, RuntimeError):
        lower = str(exc).lower()
        if "openai" in lower or "openai_api_key" in lower:
            return (
                "El servicio de lectura de facturas no está disponible. "
                "Contacte al administrador."
            )
        if "superusuario" in lower:
            return "No hay usuario del sistema para registrar la factura. Contacte soporte."
        return mensaje_desde_texto_tecnico(str(exc), adjunto_nombre=adjunto_nombre)

    if isinstance(exc, IntegrityError):
        return "Ya existe una factura registrada desde este correo."

    if isinstance(exc, DocumentoCreateError):
        return _adaptar_mensaje_api(mensaje_desde_exc(exc))

    tipo_nombre = type(exc).__name__.lower()
    if "ratelimit" in tipo_nombre or "rate_limit" in str(exc).lower():
        return (
            "El servicio de lectura está temporalmente saturado. "
            "Intente reenviar el correo más tarde."
        )
    if "timeout" in tipo_nombre or "timeout" in str(exc).lower():
        return (
            "La lectura de la factura tardó demasiado. "
            "Intente con un archivo más liviano o reenvíe el correo."
        )

    try:
        from rest_framework.exceptions import APIException

        if isinstance(exc, APIException):
            return _adaptar_mensaje_api(mensaje_desde_exc(exc))
    except ImportError:
        pass

    traducido = mensaje_desde_texto_tecnico(str(exc), adjunto_nombre=adjunto_nombre)
    if traducido != _prefijo_adjunto(adjunto_nombre, _FALLBACK_ERROR):
        return traducido

    return _prefijo_adjunto(adjunto_nombre, _FALLBACK_ERROR)


def resolver_detalle_log(log: Union[CorreoFacturaCompraLog, Any]) -> str:
    """Detalle unificado para columna de auditoría."""
    estado = getattr(log, "estado", "") or ""
    adjunto = getattr(log, "adjunto_nombre", "") or ""

    if estado == EstadoCorreoFacturaLogChoices.PROCESADO:
        return "Factura registrada correctamente."

    if estado == EstadoCorreoFacturaLogChoices.REVISION_MANUAL:
        return "Factura registrada; requiere revisar datos o productos no vinculados."

    if estado == EstadoCorreoFacturaLogChoices.DESCARTADO:
        motivo = getattr(log, "motivo_descarte", "") or ""
        return mensaje_descarte(motivo, adjunto_nombre=adjunto)

    if estado == EstadoCorreoFacturaLogChoices.ERROR:
        detalle = (getattr(log, "error_detalle", "") or "").strip()
        if not detalle:
            return _prefijo_adjunto(adjunto, _FALLBACK_ERROR)
        if es_detalle_tecnico(detalle):
            return mensaje_desde_texto_tecnico(detalle, adjunto_nombre=adjunto)
        return _prefijo_adjunto(adjunto, detalle)

    return "—"
