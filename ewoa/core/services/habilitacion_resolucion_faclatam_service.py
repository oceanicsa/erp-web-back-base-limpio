"""Registro en Faclatam de resoluciones guardadas en el wizard de habilitación DIAN."""

import logging
from typing import Any, Dict, Optional, Tuple

from django.contrib.auth.models import AbstractUser

from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_faclatam import (
    FaclatamEmpresaRequiredError,
    FaclatamError,
)
from ewoa.inventory.errors.errores_resoluciones import ResolucionesValidationError
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.resoluciones_services import ResolucionesService

logger = logging.getLogger(__name__)

TIPO_FACTURACION_DIAN_A_CLASE = {
    "FACTURA ELECTRONICA DE VENTA": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    "DOCUMENTO SOPORTE": TipoDocumentoConstants.CLASE_DOC_SOPORTE,
    "POS ELECTRONICO": 20,
}


def _resultado(
    estado: str,
    message: str,
    solucion: str = "",
    peticion_id: Optional[int] = None,
) -> Dict[str, Any]:
    return {
        "estado": estado,
        "message": message,
        "solucion": solucion,
        "peticion_id": peticion_id,
    }


def _resolver_tipo_documento(
    db_name: str,
    tipo_documento_id: Optional[int],
    tipo_facturacion: Optional[str],
) -> Tuple[Optional[TipoDocumento], str, str]:
    if tipo_documento_id:
        try:
            return (
                TipoDocumento.objects.using(db_name).get(pk=tipo_documento_id),
                "",
                "",
            )
        except TipoDocumento.DoesNotExist:
            return (
                None,
                "El tipo de documento indicado no existe.",
                "Seleccione un tipo de documento válido en inventario.",
            )

    if tipo_facturacion:
        clase = TIPO_FACTURACION_DIAN_A_CLASE.get((tipo_facturacion or "").strip())
        if clase is None:
            return (
                None,
                "Este tipo de facturación no aplica registro electrónico en Faclatam.",
                "Use factura electrónica, documento soporte o POS electrónico, "
                "o indique tipo_documento_id.",
            )
        qs = TipoDocumento.objects.using(db_name).filter(
            clase_documento=clase,
            es_documento_electronico=True,
        )
        if qs.count() == 1:
            return qs.first(), "", ""
        if qs.count() == 0:
            return (
                None,
                "No hay tipo de documento electrónico configurado para esta modalidad.",
                "Configure el tipo de documento en inventario o envíe tipo_documento_id.",
            )
        return (
            None,
            "Hay varios tipos de documento compatibles; debe indicar cuál usar.",
            "Envíe tipo_documento_id en la solicitud.",
        )

    return (
        None,
        "Faltan datos para registrar la resolución en Faclatam.",
        "Indique tipo_documento_id y bodega_id (como en el módulo de resoluciones).",
    )


def _resolver_bodega(
    db_name: str,
    bodega_id: Optional[int],
    prefijo: str,
) -> Tuple[Optional[Bodega], str, str]:
    if bodega_id:
        try:
            return Bodega.objects.using(db_name).get(pk=bodega_id), "", ""
        except Bodega.DoesNotExist:
            return (
                None,
                "La bodega indicada no existe.",
                "Seleccione una bodega válida.",
            )

    pref = (prefijo or "").strip()
    if pref:
        qs = Bodega.objects.using(db_name).filter(prefijo__iexact=pref)
        if qs.count() == 1:
            return qs.first(), "", ""
        if qs.count() > 1:
            return (
                None,
                f"Varias bodegas usan el prefijo «{pref}».",
                "Indique bodega_id en la solicitud.",
            )

    return (
        None,
        "Falta la bodega para registrar en Faclatam.",
        "Indique bodega_id (punto de venta / establecimiento).",
    )


def registrar_resolucion_habilitacion_en_faclatam(
    user: AbstractUser,
    resolucion: Resolucion,
    *,
    tipo_documento_id: Optional[int] = None,
    bodega_id: Optional[int] = None,
    tipo_facturacion: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Tras guardar la resolución en ERP, encola el mismo flujo que inventario/resoluciones.
    Si faltan datos, devuelve estado omitido (la resolución ya quedó en BD).
    """
    if not getattr(user, "empresa", None) or not user.empresa:
        return _resultado(
            "omitido",
            "No se encoló Faclatam: el usuario no tiene empresa.",
            "Asigne empresa al usuario.",
        )

    db_name = get_company_db_name(user.empresa.id) or "default"
    tipo_doc, msg_t, sol_t = _resolver_tipo_documento(
        db_name, tipo_documento_id, tipo_facturacion
    )
    if not tipo_doc:
        return _resultado("omitido", msg_t, sol_t)

    bodega, msg_b, sol_b = _resolver_bodega(
        db_name, bodega_id, resolucion.prefijo_facturacion
    )
    if not bodega:
        return _resultado("omitido", msg_b, sol_b)

    if not getattr(tipo_doc, "es_documento_electronico", False):
        return _resultado(
            "omitido",
            "El tipo de documento no es electrónico; no aplica Faclatam.",
            "Use un tipo de documento electrónico.",
        )

    resolucion.tipo_documento = tipo_doc
    resolucion.bodega = bodega
    resolucion.save(
        using=db_name,
        update_fields=["tipo_documento", "bodega", "updated_at"],
    )

    validated = {
        "tipo_documento": tipo_doc,
        "bodega": bodega,
        "numero_resolucion": resolucion.numero_resolucion,
        "fecha_expedicion": resolucion.fecha_expedicion,
        "vigencia": int(resolucion.vigencia or 0),
        "tipo": int(resolucion.tipo or 0),
        "factura_inicial": int(resolucion.factura_inicial or 0),
        "factura_final": int(resolucion.factura_final or 0),
        "prefijo_facturacion": (resolucion.prefijo_facturacion or "").strip()
        or getattr(bodega, "prefijo", "")
        or "",
    }

    try:
        result = ResolucionesService.encolar_registro_faclatam_desde_validated(
            user,
            validated,
            origen_habilitacion_dian=True,
        )
        return _resultado(
            "encolado",
            "Resolución en proceso de registro en Faclatam.",
            "",
            peticion_id=result.get("id"),
        )
    except ResolucionesValidationError as exc:
        detail = getattr(exc, "detail", None) or {}
        if isinstance(detail, dict):
            msg = detail.get("message") or str(exc)
            sol = ""
            errs = detail.get("errors")
            if isinstance(errs, list) and errs:
                sol = (errs[0] or {}).get("solution", "") or ""
            elif isinstance(errs, dict):
                first = next(iter(errs.values()), None)
                if isinstance(first, list) and first:
                    sol = str(first[0])
        else:
            msg = str(exc)
            sol = ""
        logger.warning(
            "Habilitación: validación Faclatam resolución %s: %s",
            resolucion.numero_resolucion,
            msg,
        )
        return _resultado("error", msg, sol)
    except FaclatamEmpresaRequiredError:
        return _resultado(
            "error",
            "No se pudo encolar Faclatam: empresa requerida.",
            "Verifique la sesión del usuario.",
        )
    except FaclatamError as exc:
        return _resultado(
            "error",
            str(exc) or "Error al encolar registro en Faclatam.",
            "Revise la configuración del operador tecnológico.",
        )
