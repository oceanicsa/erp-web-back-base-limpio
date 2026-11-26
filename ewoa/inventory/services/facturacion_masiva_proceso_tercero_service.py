"""
Generación de facturas — facturación masiva (un tercero por transacción).
"""

# pylint: disable=broad-exception-caught,protected-access

from __future__ import annotations

import logging
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
    ContabilizarDocumentoManualService,
)
from ewoa.core.middleware import get_current_db_name
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
    EstadoInterfazCxcChoices,
    OrigenChoices,
)
from ewoa.inventory.models.facturacion_masiva import (
    EstadoFacturacionMasivaDetalle,
    FacturacionMasivaEjecucionDetalle,
    FacturacionMasivaPeriodoFacturado,
    FacturacionMasivaTerceroProducto,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqTipoDocumentoChoices,
    ModoInterfazCxcChoices,
)
from ewoa.inventory.serializers.documentos import (
    DocumentoItemSerializer,
    DocumentoSerializer,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.facturacion_masiva_helpers import (
    debe_pagar_tras_crear,
    mensaje_excepcion_proceso_fm,
    resolver_bodega_id_por_prefijo,
    resolver_cantidad_producto,
    resolver_forma_pago_id,
    resolver_precio_venta_producto,
    resolver_vendedor_id,
)
from ewoa.inventory.utils.interfaz_contabilidad import (
    documento_requiere_interfaz_contabilidad,
)

logger = logging.getLogger(__name__)


def _parte_cxc_detalle_exito(documento: Documento, tipo) -> str | None:
    if tipo.modo_interfaz_cxc != ModoInterfazCxcChoices.INTERFAZ_CXC:
        if documento.es_pagado():
            return _("Pagado")
        return None
    if not DocumentoService._plazo_documento_mayor_a_cero(documento):
        if documento.es_pagado():
            return _("Pagado")
        return None
    if documento.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO:
        return _("CxC")
    return _("CxC pendiente")


def _parte_contabilidad_detalle_exito(documento: Documento) -> str | None:
    if not documento_requiere_interfaz_contabilidad(documento):
        return None
    estado = documento.estado_interfaz_contabilidad
    if estado == EstadoInterfazContabilidadChoices.INTERFAZADO:
        return _("Contabilizada")
    if estado == EstadoInterfazContabilidadChoices.EN_PROCESO:
        return _("Contabilidad en proceso")
    return _("Pendiente de contabilizar")


def _detalle_documento_exito(documento: Documento) -> str:
    documento = Documento.objects.select_related("tipo_de_documento").get(
        pk=documento.pk
    )
    tipo = documento.tipo_de_documento
    partes = [_("Creada")]
    parte_cxc = _parte_cxc_detalle_exito(documento, tipo)
    if parte_cxc:
        partes.append(parte_cxc)
    parte_ctb = _parte_contabilidad_detalle_exito(documento)
    if parte_ctb:
        partes.append(parte_ctb)
    elif tipo.es_documento_electronico:
        partes.append(_("Pendiente DIAN"))
    return " — ".join(str(p) for p in partes)


def _texto_error_contabilidad_fm(exc: Exception) -> str:
    if isinstance(exc, ContabilizarDocumentoManualError):
        detail = getattr(exc, "detail", None)
        if isinstance(detail, dict):
            msg = detail.get("message") or detail.get("mensaje")
            if msg:
                return str(msg)
    return str(exc)


def _contabilizar_post_commit_fm(
    user: AbstractUser,
    documento_id: int,
    db_alias: str,
) -> list[str]:
    """
    Tras commit de factura+pago; factura ya persistida si falla regla contable.
    """
    notas: list[str] = []
    try:
        ContabilizarDocumentoManualService.ejecutar(user, documento_id)
    except ContabilizarDocumentoManualError as exc:
        detail = getattr(exc, "detail", None)
        code = None
        if isinstance(detail, dict):
            errs = detail.get("errors") or []
            if errs and isinstance(errs[0], dict):
                code = errs[0].get("code")
        if code in (
            "CTB_MANUAL_YA",
            "CTB_MANUAL_MODO",
            "CTB_MANUAL_MODULO",
            "CTB_MANUAL_DETALLE",
        ):
            return notas
        documento = (
            Documento.objects.using(db_alias)
            .only("estado_interfaz_contabilidad", "pk")
            .get(pk=documento_id)
        )
        if (
            documento.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        ):
            return notas
        notas.append(
            _("Error al contabilizar: %(msg)s")
            % {"msg": _texto_error_contabilidad_fm(exc)}
        )
        return notas
    except Exception as exc:
        logger.exception(
            "Facturación masiva contabilidad post-commit doc_id=%s", documento_id
        )
        notas.append(_("Error al contabilizar: %(msg)s") % {"msg": str(exc)})
        return notas

    documento = Documento.objects.using(db_alias).get(pk=documento_id)
    if documento_requiere_interfaz_contabilidad(documento):
        if (
            documento.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        ):
            notas.append(_("Contabilizada"))
        else:
            notas.append(_("Pendiente de contabilizar"))
    return notas


class FacturacionMasivaProcesoTerceroService:
    @classmethod
    def procesar_detalle(
        cls,
        user: AbstractUser,
        detalle: FacturacionMasivaEjecucionDetalle,
    ) -> FacturacionMasivaEjecucionDetalle:
        # pylint: disable=too-many-locals,too-many-return-statements,too-many-branches
        # pylint: disable=too-many-statements,broad-exception-caught
        ejecucion = detalle.ejecucion
        tipo = ejecucion.tipo_documento
        db_alias = get_current_db_name() or resolve_tenant_db_alias(user)
        detalle_pk = detalle.pk
        try:
            with transaction.atomic(using=db_alias):
                detalle = (
                    FacturacionMasivaEjecucionDetalle.objects.using(db_alias)
                    .select_for_update(of=("self",))
                    .select_related(
                        "ejecucion__tipo_documento",
                        "tercero",
                        "config",
                    )
                    .get(pk=detalle.pk)
                )
                if detalle.estado != EstadoFacturacionMasivaDetalle.PENDIENTE:
                    return detalle
                if not detalle.config or not detalle.config.activo:
                    cls._marcar_error(detalle, _("Configuración inactiva o ausente."))
                    return detalle
                if not ejecucion.permitir_repetir_periodo:
                    if FacturacionMasivaPeriodoFacturado.objects.filter(
                        tercero_id=detalle.tercero_id,
                        anio=ejecucion.anio,
                        mes=ejecucion.mes,
                    ).exists():
                        cls._marcar_omitido(
                            detalle,
                            _("Ya existe factura masiva para este periodo."),
                        )
                        return detalle
                bodega_id = resolver_bodega_id_por_prefijo(ejecucion.prefijo)
                if not bodega_id:
                    cls._marcar_error(
                        detalle,
                        _("Bodega no encontrada para el prefijo indicado."),
                    )
                    return detalle
                lineas = list(
                    FacturacionMasivaTerceroProducto.objects.filter(
                        config_id=detalle.config_id
                    ).select_related("producto")
                )
                if not lineas:
                    cls._marcar_error(
                        detalle,
                        _("El tercero no tiene productos configurados."),
                    )
                    return detalle
                items_payload: list[dict[str, Any]] = []
                for lp in lineas:
                    prod = lp.producto
                    if not prod.activo:
                        cls._marcar_error(
                            detalle,
                            _("producto «%(desc)s» inactivo, la factura no se creó")
                            % {"desc": prod.descripcion},
                        )
                        return detalle
                    if lp.cantidad is not None and lp.cantidad <= 0:
                        cls._marcar_error(
                            detalle,
                            _("La cantidad debe ser mayor que cero."),
                        )
                        return detalle
                    cant = resolver_cantidad_producto(lp.cantidad)
                    precio = resolver_precio_venta_producto(prod, lp.precio_unitario)
                    if precio <= 0:
                        cls._marcar_error(
                            detalle,
                            _("Producto «%(desc)s» sin precio vigente.")
                            % {"desc": prod.descripcion},
                        )
                        return detalle
                    row: dict[str, Any] = {
                        "bodega": bodega_id,
                        "producto": prod.id,
                        "cantidad": str(cant),
                        "precio_unitario": str(precio),
                    }
                    if prod.tarifa_iva_id:
                        row["impuesto_iva"] = prod.tarifa_iva_id
                    if lp.descuento_porcentaje and lp.descuento_porcentaje > 0:
                        row["descuento_porcentaje"] = str(lp.descuento_porcentaje)
                    elif lp.descuento_valor and lp.descuento_valor > 0:
                        row["descuento_valor"] = str(lp.descuento_valor)
                    obs = (lp.observacion or "").strip()
                    if obs:
                        row["observaciones"] = obs
                    items_payload.append(row)
                if debe_pagar_tras_crear(tipo) and not resolver_forma_pago_id(tipo):
                    cls._marcar_error(
                        detalle,
                        _("Falta forma de pago predeterminada del tipo documento."),
                    )
                    return detalle
                vendedor_id = resolver_vendedor_id(tipo)
                if (
                    tipo.cab_req_vendedor == CabReqTipoDocumentoChoices.SI_REQUERIDO
                    and not vendedor_id
                ):
                    cls._marcar_error(
                        detalle,
                        _("Falta vendedor predeterminado del tipo documento."),
                    )
                    return detalle
                doc_payload: dict[str, Any] = {
                    "tipo_de_documento": tipo.id,
                    "prefijo": ejecucion.prefijo,
                    "fecha": ejecucion.fecha_factura.isoformat(),
                    "tercero": detalle.tercero_id,
                    "observaciones": ejecucion.observacion or "",
                    "origen": OrigenChoices.DIGITADO,
                }
                if vendedor_id:
                    doc_payload["vendedor"] = vendedor_id
                doc_serializer = DocumentoSerializer(data=doc_payload)
                resultado_doc = DocumentoService.crear_documento(
                    user,
                    doc_serializer,
                    omitir_validacion_dia_caja=True,
                )
                doc_id = int(resultado_doc["data"]["id"])
                for item_data in items_payload:
                    item_data["documento"] = doc_id
                    item_serializer = DocumentoItemSerializer(data=item_data)
                    DocumentoItemService.crear_item(user, item_serializer)
                documento = Documento.objects.get(pk=doc_id)
                forma_pago_id = resolver_forma_pago_id(tipo)
                if debe_pagar_tras_crear(tipo):
                    DocumentoService.pagar_documento(
                        user,
                        doc_id,
                        {
                            "pagos": [
                                {
                                    "forma_pago": forma_pago_id,
                                    "valor_pago": str(documento.tot_gran_total),
                                }
                            ],
                            "imprimir": False,
                        },
                        omitir_validacion_dia_caja=True,
                    )
                    documento.refresh_from_db()
                documento.refresh_from_db()
                FacturacionMasivaPeriodoFacturado.objects.update_or_create(
                    tercero_id=detalle.tercero_id,
                    anio=ejecucion.anio,
                    mes=ejecucion.mes,
                    defaults={
                        "documento_id": doc_id,
                        "ejecucion": ejecucion,
                    },
                )
                detalle_pk = detalle.pk
                detalle.estado = EstadoFacturacionMasivaDetalle.CORRECTO
                detalle.documento_id = doc_id
                detalle.valor_factura = documento.tot_gran_total
                detalle.detalle = _detalle_documento_exito(documento)
                detalle.procesado_en = timezone.now()
                detalle.save(
                    update_fields=[
                        "estado",
                        "documento_id",
                        "valor_factura",
                        "detalle",
                        "procesado_en",
                    ]
                )

                def _post_commit_contabilidad() -> None:
                    notas = _contabilizar_post_commit_fm(user, doc_id, db_alias)
                    if not notas:
                        return
                    fila = FacturacionMasivaEjecucionDetalle.objects.using(
                        db_alias
                    ).get(pk=detalle_pk)
                    extra = " — ".join(notas)
                    base = (fila.detalle or "").strip()
                    nuevo = f"{base} — {extra}" if base else extra
                    FacturacionMasivaEjecucionDetalle.objects.using(db_alias).filter(
                        pk=detalle_pk
                    ).update(detalle=nuevo)

                transaction.on_commit(_post_commit_contabilidad, using=db_alias)
        except Exception as exc:
            logger.exception(
                "Facturación masiva detalle %s tercero %s",
                detalle_pk,
                getattr(detalle, "tercero_id", None),
            )
            mensaje = mensaje_excepcion_proceso_fm(exc)
            with transaction.atomic(using=db_alias):
                fila = FacturacionMasivaEjecucionDetalle.objects.using(db_alias).get(
                    pk=detalle_pk
                )
                cls._marcar_error(fila, mensaje, db_alias)
            detalle = FacturacionMasivaEjecucionDetalle.objects.using(db_alias).get(
                pk=detalle_pk
            )
        return detalle

    @staticmethod
    def _marcar_error(
        detalle: FacturacionMasivaEjecucionDetalle,
        mensaje: str,
        db_alias: str | None = None,
    ) -> None:
        detalle.estado = EstadoFacturacionMasivaDetalle.ERROR
        detalle.detalle = mensaje
        detalle.procesado_en = timezone.now()
        campos = ["estado", "detalle", "procesado_en"]
        if db_alias:
            detalle.save(update_fields=campos, using=db_alias)
            return
        detalle.save(update_fields=campos)

    @staticmethod
    def _marcar_omitido(
        detalle: FacturacionMasivaEjecucionDetalle, mensaje: str
    ) -> None:
        detalle.estado = EstadoFacturacionMasivaDetalle.OMITIDO
        detalle.detalle = mensaje
        detalle.procesado_en = timezone.now()
        detalle.save(update_fields=["estado", "detalle", "procesado_en"])
