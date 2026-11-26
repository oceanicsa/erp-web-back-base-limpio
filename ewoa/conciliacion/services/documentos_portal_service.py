"""
Recepción de documentos electrónicos faltantes enviados por el Portal (HU-CDE-001).

El portal envía documentos que existen en DIAN pero no en el ERP.
El ERP los crea en estado PENDIENTE_CONTABILIDAD (no contabiliza automáticamente).

Tipos soportados: FC, NC FC, ND FC (facturas/notas de compra).
Identificador único: CUFE (evita duplicados).
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.models.tercero import Tercero
from ewoa.conciliacion.errors.errores_conciliacion import (
    ConciliacionError,
    ConciliacionParametroRequeridoError,
)
from ewoa.inventory.constants.documento_constants import Origen
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.models.forma_pago import FormaDePago, ValoresMetodoDePagoDian
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.documento_desde_xml_service import DocumentoDesdeXmlService
from ewoa.inventory.services.documento_services import DocumentoService

logger = logging.getLogger(__name__)
User = get_user_model()


class DocumentoPayloadAdapter:
    """Adaptador de serializer con validated_data para DocumentoService.crear_documento."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.validated_data = data


# Mapa código portal → clase interna
_TIPO_PORTAL_A_CLASE: dict[str, int] = {
    "FC": TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    "NC FC": TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
    "ND FC": TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
    # Alias sin espacio
    "NCFC": TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
    "NDFC": TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
}


class ConciliacionDocumentoPortalError(ConciliacionError):
    """Error al procesar un documento del portal."""

    def __init__(self, mensaje: str) -> None:
        self.mensaje = mensaje
        super().__init__(mensaje)


def _normalizar_nit(nit: str) -> str:
    return (nit or "").replace(".", "").replace("-", "").replace(" ", "").strip()


def _parse_decimal(valor: Any, nombre_campo: str = "valor") -> Decimal:
    if valor is None or valor == "":
        return Decimal("0")
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, (int, float)):
        return Decimal(str(valor))
    try:
        return Decimal(str(valor).replace(",", ".").strip())
    except (InvalidOperation, ValueError) as exc:
        raise ConciliacionDocumentoPortalError(
            f"Valor numérico no válido para '{nombre_campo}': {valor}"
        ) from exc


def _parse_fecha(fecha_str: str) -> date:
    raw = (fecha_str or "").strip()[:10]
    try:
        return date.fromisoformat(raw)
    except ValueError:
        try:
            return datetime.strptime(raw, "%Y/%m/%d").date()
        except ValueError as exc:
            raise ConciliacionDocumentoPortalError(
                f"Fecha inválida: '{fecha_str}'. Use YYYY-MM-DD."
            ) from exc


def _resolver_tipo_documento(codigo_portal: str) -> TipoDocumento:
    clave = (codigo_portal or "").strip().upper()
    clase = _TIPO_PORTAL_A_CLASE.get(clave)
    if clase is None:
        raise ConciliacionDocumentoPortalError(
            f"Tipo de documento no soportado: '{codigo_portal}'. "
            "Soportados: FC, NC FC, ND FC."
        )
    tipo = (
        TipoDocumento.objects.filter(
            clase_documento=clase,
            activo=True,
            es_documento_electronico=True,
        )
        .order_by("id")
        .first()
    )
    if not tipo:
        tipo = (
            TipoDocumento.objects.filter(clase_documento=clase, activo=True)
            .order_by("id")
            .first()
        )
    if not tipo:
        raise ConciliacionDocumentoPortalError(
            f"No hay tipo de documento activo para clase {clave}."
        )
    return tipo


def _documento_externo_portal(datos: dict[str, Any]) -> str:
    prefijo = (datos.get("prefijo") or "").strip()
    folio = (datos.get("folio") or datos.get("numeroDocumento") or "").strip()
    if prefijo and folio:
        return f"{prefijo}{folio}"
    return folio or prefijo


def _validar_item_documento(item: Any, indice: int) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ConciliacionParametroRequeridoError(
            f"El documento en posición {indice} debe ser un objeto JSON."
        )
    cufe = (item.get("cufe") or "").strip()
    if not cufe:
        raise ConciliacionParametroRequeridoError(
            f"El documento en posición {indice} requiere el campo 'cufe'."
        )
    tipo = (item.get("tipo_documento") or item.get("TipoDocumento") or "").strip()
    if not tipo:
        raise ConciliacionParametroRequeridoError(
            f"El documento en posición {indice} requiere 'tipo_documento'."
        )
    nit = _normalizar_nit(item.get("nit") or "")
    if not nit:
        raise ConciliacionParametroRequeridoError(
            f"El documento en posición {indice} requiere 'nit'."
        )
    fecha_raw = item.get("fecha") or ""
    if not fecha_raw:
        raise ConciliacionParametroRequeridoError(
            f"El documento en posición {indice} requiere 'fecha'."
        )
    return item


def _buscar_tercero_por_nit(nit: str) -> Tercero:
    nit_norm = _normalizar_nit(nit)
    tercero = (
        Tercero.objects.filter(identificacion=nit_norm, activo=True)
        .order_by("id")
        .first()
    )
    if not tercero:
        raise ConciliacionDocumentoPortalError(
            f"No existe tercero activo con NIT {nit_norm}. "
            "Regístrelo en el ERP primero."
        )
    return tercero


def _crear_documento_desde_portal(
    user: User,
    datos: dict[str, Any],
) -> tuple[Documento, bool]:
    """
    Crea un documento de compra desde datos del portal.

    Returns:
        (documento, ya_existia)
    """
    cufe = (datos.get("cufe") or "").strip()
    tipo_codigo = (
        datos.get("tipo_documento") or datos.get("TipoDocumento") or ""
    ).strip()
    tipo_documento = _resolver_tipo_documento(tipo_codigo)
    nit = _normalizar_nit(datos.get("nit") or "")
    tercero = _buscar_tercero_por_nit(nit)
    fecha = _parse_fecha(datos.get("fecha") or "")
    documento_externo = _documento_externo_portal(datos)
    if not documento_externo:
        raise ConciliacionDocumentoPortalError(
            "Se requiere 'folio' o 'prefijo'+'folio' como número de documento externo."
        )

    existente, motivo = (
        DocumentoDesdeXmlService._buscar_compra_existente_por_cufe_o_externo(
            tipo_documento, tercero, cufe, documento_externo
        )
    )
    if existente:
        return existente, True

    prefijo_erp = DocumentoDesdeXmlService._resolver_prefijo_erp(tipo_documento)
    forma_de_pago = (
        FormaDePago.objects.filter(
            metodo_pago_dian=ValoresMetodoDePagoDian.CREDITO,
            activo=True,
        ).first()
        or FormaDePago.objects.filter(activo=True).first()
        or FormaDePago.objects.first()
    )

    payload: dict[str, Any] = {
        "tipo_de_documento": tipo_documento.id,
        "prefijo": prefijo_erp,
        "fecha": fecha.isoformat(),
        "tercero": tercero.id,
        "documento_externo": documento_externo,
        "origen": Origen.IMPORTADO,
    }
    if forma_de_pago:
        payload["forma_de_pago"] = forma_de_pago.id

    nombre_tercero = (datos.get("nombre") or "").strip()
    observaciones = f"Documento recibido desde Portal Conciliación DIAN."
    if nombre_tercero:
        observaciones += f" Emisor: {nombre_tercero}."
    payload["observaciones"] = observaciones

    DocumentoService.asegurar_tipo_contabilidad_para_tipo_documento(
        user, tipo_documento
    )
    result = DocumentoService.crear_documento(user, DocumentoPayloadAdapter(payload))
    documento = Documento.objects.get(pk=result["data"]["id"])

    # Totales del portal (valor total incluye impuestos)
    total = _parse_decimal(datos.get("total") or datos.get("valorTotal"), "total")
    iva = _parse_decimal(datos.get("iva"), "iva")
    base = total - iva if total >= iva else total

    update_fields = [
        "tot_gran_total",
        "tot_valor_total",
        "estado_interfaz_contabilidad",
    ]
    documento.tot_gran_total = total
    documento.tot_valor_total = base
    documento.estado_interfaz_contabilidad = (
        EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
    )
    documento.save(update_fields=update_fields)

    # Documento electrónico con CUFE
    electronico = documento.documentos_electronicos.first()
    if electronico is None:
        DocumentoElectronico.objects.create(
            documento=documento,
            cufe=cufe,
            estado_envio=EstadoEnvioChoices.ENVIADO,
        )
    elif not electronico.cufe:
        electronico.cufe = cufe
        electronico.save(update_fields=["cufe"])

    logger.info(
        "Documento portal creado id=%s cufe=%s externo=%s total=%s",
        documento.id,
        cufe,
        documento_externo,
        total,
    )
    return documento, False


def recibir_documentos_pendientes(
    user: User,
    documentos_raw: Any,
) -> list[dict[str, Any]]:
    """
    Procesa una lista de documentos enviados por el portal.

    Args:
        user: Usuario autenticado (sesión ERP o JWT del portal).
        documentos_raw: Lista JSON de documentos.

    Returns:
        Lista de resultados por documento con estado creado/ya_existia/error.
    """
    if documentos_raw is None:
        raise ConciliacionParametroRequeridoError(
            "Se requiere un array de documentos en el body."
        )
    if not isinstance(documentos_raw, list):
        raise ConciliacionParametroRequeridoError(
            "El body debe ser un array JSON de documentos."
        )
    if not documentos_raw:
        raise ConciliacionParametroRequeridoError("La lista de documentos está vacía.")

    resultados: list[dict[str, Any]] = []
    for idx, item in enumerate(documentos_raw):
        cufe = (item.get("cufe") if isinstance(item, dict) else None) or ""
        try:
            with transaction.atomic():
                datos = _validar_item_documento(item, idx)
                cufe = (datos.get("cufe") or "").strip()
                documento, ya_existia = _crear_documento_desde_portal(user, datos)
                resultados.append(
                    {
                        "cufe": cufe,
                        "documento_id": documento.id,
                        "documento_externo": documento.documento_externo,
                        "estado": "ya_existia" if ya_existia else "creado",
                        "estado_contabilizacion": "PENDIENTE",
                    }
                )
        except ConciliacionDocumentoPortalError as exc:
            resultados.append(
                {
                    "cufe": cufe,
                    "estado": "error",
                    "mensaje": exc.mensaje,
                }
            )
        except ConciliacionParametroRequeridoError as exc:
            resultados.append(
                {
                    "cufe": cufe,
                    "estado": "error",
                    "mensaje": exc.detail.get("detail", str(exc)),
                }
            )
        except Exception:
            logger.exception("Error creando documento portal idx=%s", idx)
            resultados.append(
                {
                    "cufe": cufe,
                    "estado": "error",
                    "mensaje": (
                        "Error interno al crear el documento. " "Revise logs del ERP."
                    ),
                }
            )

    return resultados
