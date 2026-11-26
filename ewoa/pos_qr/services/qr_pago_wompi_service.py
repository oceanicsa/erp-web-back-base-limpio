"""Checkout y confirmación de pago Wompi para pedidos QR (HU-03/HU-04).

Al aprobar Wompi se registra el pago en caja con forma de pago «QR»
(DocumentoService.pagar_documento). El documento puede seguir visible en Touch hasta que
el operador pulse Cerrar (libera mesa / cierra edición).
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import requests
from django.db import transaction
from django.utils import timezone

from ewoa.common.models.tercero import NaturalezaJuridica, Tercero
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEdicionChoices,
    EstadoPagoChoices,
)
from ewoa.pos.services.item_documento_services import PosItemDocumentoService
from ewoa.pos_qr.constants import (
    QR_CARRITO_EXPIRACION_MINUTOS,
    QR_PAGO_MAX_INTENTOS_FALLIDOS,
)
from ewoa.pos_qr.errors.errores_qr_pago import (
    QrPagoConfigError,
    QrPagoFirmaInvalidaError,
    QrPagoNotFoundError,
    QrPagoValidationError,
)
from ewoa.pos_qr.models.pasarela_wompi_config import (
    AmbienteWompiChoices,
    PasarelaWompiConfig,
)
from ewoa.pos_qr.models.qr_pago_wompi import QrPagoWompi, QrPagoWompiEstadoChoices
from ewoa.pos_qr.services.pasarela_wompi_config_service import (
    WOMPI_BASE,
    PasarelaWompiConfigService,
)
from ewoa.pos_qr.services.qr_token_resolver import QrTokenResolver

logger = logging.getLogger(__name__)

ESTADO_WOMPI_A_INTERNO = {
    "APPROVED": QrPagoWompiEstadoChoices.APROBADO,
    "DECLINED": QrPagoWompiEstadoChoices.RECHAZADO,
    "ERROR": QrPagoWompiEstadoChoices.ERROR,
    "VOIDED": QrPagoWompiEstadoChoices.CANCELADO,
    "PENDING": QrPagoWompiEstadoChoices.PENDIENTE,
}


class QrPagoWompiService:
    """
    Iniciar checkout, consultar estado y confirmar vía webhook.
    """

    @classmethod
    def iniciar_checkout(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        token: str,
        documento_id: int,
        *,
        propina: Decimal | None = None,
        mesa_id_override: int | None = None,
        mesa_nombre_override: str | None = None,
    ) -> dict[str, Any]:
        if mesa_id_override is not None:
            from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
                FacturacionQrTokenResolver,
            )

            ctx = FacturacionQrTokenResolver.resolve(
                token, bind_tenant=True, public=True
            )
            mesa_id = int(mesa_id_override)
            mesa_nombre = mesa_nombre_override or getattr(
                ctx.empresa, "razon_social", ""
            )
        else:
            ctx = QrTokenResolver.resolve(token, bind_tenant=True, public=True)
            mesa_id = ctx.mesa_id
            mesa_nombre = ctx.mesa.descripcion
        from ewoa.pos_qr.services.qr_pago_checkout_service import QrPagoCheckoutService

        config = PasarelaWompiConfigService.get_or_none()
        if not config or not config.esta_validada:
            raise QrPagoConfigError(
                detail={
                    "message": "La pasarela de pagos no está lista",
                    "errors": [
                        {
                            "code": "QRPAGO_010",
                            "message": "El local aún no configuró Wompi para pagos QR",
                            "solution": "Solicite ayuda al mesero",
                            "field": "pasarela",
                        }
                    ],
                }
            )

        integrity = (config.obtener_integrity_secret() or "").strip()
        if not integrity:
            raise QrPagoConfigError(
                detail={
                    "message": "Falta el secret de integridad de Wompi",
                    "errors": [
                        {
                            "code": "QRPAGO_011",
                            "message": (
                                "Configure el integrity secret en "
                                "Configuración → Portal Pagos"
                            ),
                            "field": "integrity_secret",
                        }
                    ],
                }
            )

        documento = cls._get_documento_para_pago(
            documento_id=documento_id,
            mesa_id=mesa_id,
            token=token,
        )

        cab_req_propina = int(
            getattr(documento.tipo_de_documento, "cab_req_propina", 0) or 0
        )
        propina_dec = QrPagoCheckoutService.normalize_propina(
            propina,
            cab_req_propina=cab_req_propina,
            documento=documento,
        )

        if cls._pedido_qr_expirado(documento):
            raise QrPagoValidationError(
                detail={
                    "message": "El pedido expiró",
                    "errors": [
                        {
                            "code": "QRPAGO_020",
                            "message": (
                                f"Han pasado más de {QR_CARRITO_EXPIRACION_MINUTOS} "
                                "minutos sin pagar. Arma el pedido de nuevo o "
                                "acércate a caja."
                            ),
                            "field": "documento_id",
                        }
                    ],
                }
            )

        if documento.qr_pagado and not documento.qr_awaiting_payment:
            pago = (
                QrPagoWompi.objects.filter(
                    documento_id=documento.id,
                    estado=QrPagoWompiEstadoChoices.APROBADO,
                )
                .order_by("-id")
                .first()
            )
            return {
                "message": "Este pedido ya fue pagado",
                "data": cls._serializar_estado(documento, pago, ya_pagado=True),
            }

        if not documento.qr_awaiting_payment:
            raise QrPagoValidationError(
                detail={
                    "message": "El pedido no está pendiente de pago",
                    "errors": [
                        {
                            "code": "QRPAGO_002",
                            "message": (
                                "No hay un cobro QR pendiente " "para este documento"
                            ),
                            "field": "documento_id",
                        }
                    ],
                }
            )

        amount_in_cents = cls._amount_in_cents(documento, propina=propina_dec)
        if amount_in_cents < 100:
            raise QrPagoValidationError(
                detail={
                    "message": "Monto inválido",
                    "errors": [
                        {
                            "code": "QRPAGO_003",
                            "message": ("El total del pedido debe ser al menos $1 COP"),
                            "field": "amount",
                        }
                    ],
                }
            )

        cls._sync_pagos_pendientes_documento(documento.id)
        documento.refresh_from_db()
        if documento.qr_pagado and not documento.qr_awaiting_payment:
            pago = (
                QrPagoWompi.objects.filter(
                    documento_id=documento.id,
                    estado=QrPagoWompiEstadoChoices.APROBADO,
                )
                .order_by("-id")
                .first()
            )
            return {
                "message": "Este pedido ya fue pagado",
                "data": cls._serializar_estado(documento, pago, ya_pagado=True),
            }

        db_alias = resolve_tenant_db_alias()
        with transaction.atomic(using=db_alias):
            documento = (
                Documento.objects.using(db_alias)
                .select_for_update()
                .get(pk=documento.pk)
            )
            amount_in_cents = cls._amount_in_cents(documento, propina=propina_dec)
            if amount_in_cents < 100:
                raise QrPagoValidationError(
                    detail={
                        "message": "Monto inválido",
                        "errors": [
                            {
                                "code": "QRPAGO_003",
                                "message": (
                                    "El total del pedido debe ser al menos $1 COP"
                                ),
                                "field": "amount",
                            }
                        ],
                    }
                )

            pendientes = list(
                QrPagoWompi.objects.using(db_alias)
                .select_for_update()
                .filter(
                    documento_id=documento.id,
                    estado=QrPagoWompiEstadoChoices.PENDIENTE,
                )
                .order_by("-id")
            )
            for extra in pendientes:
                extra.estado = QrPagoWompiEstadoChoices.CANCELADO
                extra.status_message = "Superseded by new checkout"
                extra.save(update_fields=["estado", "status_message", "updated_at"])

            referencia = cls._nueva_referencia(ctx.empresa_id, documento.id)
            pago = QrPagoWompi.objects.using(db_alias).create(
                referencia=referencia,
                documento=documento,
                mesa_id=mesa_id,
                token=token,
                amount_in_cents=amount_in_cents,
                propina=propina_dec,
                currency="COP",
                estado=QrPagoWompiEstadoChoices.PENDIENTE,
            )

            firma = cls._firma_integridad(
                referencia=pago.referencia,
                amount_in_cents=amount_in_cents,
                currency="COP",
                secret=integrity,
            )

        return {
            "message": "Checkout listo",
            "data": {
                "documento_id": documento.id,
                "mesa_nombre": mesa_nombre,
                "referencia": pago.referencia,
                "amount_in_cents": amount_in_cents,
                "currency": "COP",
                "public_key": config.llave_publica,
                "integrity": firma,
                "ambiente": config.ambiente,
                "estado": pago.estado,
                "awaiting_payment": True,
                "pagado": False,
                "gran_total": str(documento.tot_gran_total or 0),
                "propina": str(propina_dec),
                "total_a_pagar": str(
                    (documento.tot_gran_total or Decimal("0")) + propina_dec
                ),
            },
        }

    @classmethod
    def consultar_estado(  # pylint: disable=too-many-arguments
        cls,
        token: str,
        *,
        documento_id: int | None = None,
        referencia: str | None = None,
        sync_wompi: bool = False,
        mesa_id_override: int | None = None,
    ) -> dict[str, Any]:
        if mesa_id_override is not None:
            from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
                FacturacionQrTokenResolver,
            )

            FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
            mesa_id = int(mesa_id_override)
        else:
            ctx = QrTokenResolver.resolve(token, bind_tenant=True, public=True)
            mesa_id = ctx.mesa_id

        pago: QrPagoWompi | None = None
        if referencia:
            pago = QrPagoWompi.objects.filter(referencia=referencia).first()
            if pago is None:
                raise QrPagoNotFoundError(
                    detail={
                        "message": "Referencia de pago no encontrada",
                        "errors": [
                            {
                                "code": "QRPAGO_404",
                                "message": "No existe ese intento de pago",
                                "field": "referencia",
                            }
                        ],
                    }
                )
            if pago.token != token or pago.mesa_id != mesa_id:
                raise QrPagoValidationError(
                    detail={
                        "message": "Pago no pertenece a esta mesa",
                        "errors": [
                            {
                                "code": "QRPAGO_005",
                                "message": (
                                    "La referencia no corresponde al código QR "
                                    "de esta mesa"
                                ),
                                "field": "referencia",
                            }
                        ],
                    }
                )
            documento = pago.documento
        else:
            if not documento_id:
                raise QrPagoValidationError(
                    detail={
                        "message": "Falta documento o referencia",
                        "errors": [
                            {
                                "code": "QRPAGO_002",
                                "message": "Indique documento_id o referencia",
                                "field": "documento_id",
                            }
                        ],
                    }
                )
            documento = cls._get_documento_para_pago(
                documento_id=documento_id,
                mesa_id=mesa_id,
                token=token,
            )
            pago = (
                QrPagoWompi.objects.filter(documento_id=documento.id)
                .order_by("-id")
                .first()
            )

        if sync_wompi and pago and pago.estado == QrPagoWompiEstadoChoices.PENDIENTE:
            cls._sync_transaccion_desde_api(pago)

        documento.refresh_from_db()
        if pago:
            pago.refresh_from_db()

        # Plan B: tras N fallos, liberar a Touch como pedido QR normal (cobro en caja).
        cls._liberar_pedido_a_caja_si_plan_b(documento)
        documento.refresh_from_db()

        return {
            "message": "Estado de pago",
            "data": cls._serializar_estado(
                documento,
                pago,
                ya_pagado=bool(documento.qr_pagado),
            ),
        }

    @staticmethod
    def _numero_visible_recibo(documento: Documento) -> str:
        prefijo = (documento.prefijo or "").strip()
        numero = documento.numero_documento
        if prefijo and numero is not None:
            return f"{prefijo}-{numero}"
        if numero is not None:
            return str(numero)
        return ""

    @staticmethod
    def _cliente_nombre_recibo(tercero: Tercero | None) -> str | None:
        if tercero is None:
            return None
        tipo = tercero.tipo_identificacion
        es_empresa = (
            tercero.naturaleza_juridica == NaturalezaJuridica.JURIDICA
            or (tipo is not None and not tipo.requiere_nombre_completo)
        )
        if es_empresa:
            razon = (tercero.descripcion or "").strip()
            return razon.split()[0] if razon else None
        nombre = (tercero.nombre_1 or "").strip()
        return nombre or None

    @staticmethod
    def _cliente_correo_recibo(tercero: Tercero | None) -> str | None:
        if tercero is None:
            return None
        elegido = ""
        for row in tercero.emails_tercero.all():
            correo = (row.email or "").strip()
            if not correo:
                continue
            if row.envio_factura_electronica:
                return correo
            if not elegido:
                elegido = correo
        return elegido or None

    @staticmethod
    def _whatsapp_url_empresa(empresa: Any) -> str | None:
        crudo = getattr(empresa, "telefono", None) or ""
        digitos = "".join(ch for ch in str(crudo) if ch.isdigit())
        if digitos.startswith("00"):
            digitos = digitos[2:]
        if len(digitos) == 10:
            digitos = f"57{digitos}"
        if len(digitos) < 10:
            return None
        return f"https://wa.me/{digitos}"

    @classmethod
    def _resumen_cliente_recibo(
        cls, documento: Documento, empresa: Any
    ) -> dict[str, Any]:
        tercero = None
        if documento.tercero_id:
            tercero = (
                Tercero.objects.select_related("tipo_identificacion")
                .prefetch_related("emails_tercero")
                .filter(pk=documento.tercero_id)
                .first()
            )
        direccion = (documento.despacho_direccion or "").strip()
        return {
            "numero_visible": cls._numero_visible_recibo(documento),
            "cliente_nombre": cls._cliente_nombre_recibo(tercero),
            "cliente_correo": cls._cliente_correo_recibo(tercero),
            "direccion": direccion or None,
            "whatsapp_url": cls._whatsapp_url_empresa(empresa),
        }

    @classmethod
    def consultar_recibo(  # pylint: disable=too-many-arguments
        cls,
        token: str,
        documento_id: int,
        *,
        mesa_id_override: int | None = None,
        mesa_nombre_override: str | None = None,
    ) -> dict[str, Any]:
        """
        Recibo detallado para el comensal tras pago aprobado.
        """
        if mesa_id_override is not None:
            from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
                FacturacionQrTokenResolver,
            )

            ctx = FacturacionQrTokenResolver.resolve(
                token, bind_tenant=True, public=True
            )
            mesa_id = int(mesa_id_override)
        else:
            ctx = QrTokenResolver.resolve(token, bind_tenant=True, public=True)
            mesa_id = ctx.mesa_id
        documento = cls._get_documento_para_pago(
            documento_id=documento_id,
            mesa_id=mesa_id,
            token=token,
        )
        if not documento.qr_pagado:
            raise QrPagoValidationError(
                detail={
                    "message": "Pago no confirmado",
                    "errors": [
                        {
                            "code": "QRPAGO_021",
                            "message": "Este pedido aún no tiene un pago confirmado",
                            "field": "documento_id",
                        }
                    ],
                }
            )

        pago = (
            QrPagoWompi.objects.filter(
                documento_id=documento.id,
                estado=QrPagoWompiEstadoChoices.APROBADO,
            )
            .order_by("-aprobado_en", "-id")
            .first()
        )
        if mesa_id_override is not None:
            mesa_nombre = mesa_nombre_override or getattr(
                ctx.empresa, "razon_social", ""
            )
        else:
            mesa_nombre = ""
            if documento.mesa_id and documento.mesa:
                mesa_nombre = documento.mesa.descripcion or ""

        items: list[dict[str, Any]] = []
        for item in documento.documentos_items.select_related("producto").order_by(
            "numero_item"
        ):
            producto = item.producto
            nombre = (getattr(producto, "descripcion", None) or "").strip()
            if not nombre:
                nombre = getattr(producto, "codigo", "") or f"Producto {producto.pk}"
            items.append(
                {
                    "nombre": nombre,
                    "cantidad": str(item.cantidad),
                    "precio_unitario": str(item.precio_unitario),
                    "subtotal": str(item.tot_gran_total or item.precio_total),
                    "observaciones": (item.observaciones or "").strip(),
                }
            )

        return {
            "message": "Recibo de pago",
            "data": {
                "documento_id": documento.id,
                "mesa_nombre": mesa_nombre,
                "gran_total": str(documento.tot_gran_total or 0),
                "referencia": pago.referencia if pago else None,
                "wompi_transaction_id": (pago.wompi_transaction_id if pago else ""),
                "aprobado_en": (
                    pago.aprobado_en.isoformat() if pago and pago.aprobado_en else None
                ),
                "items": items,
                **cls._resumen_cliente_recibo(
                    documento, getattr(ctx, "empresa", None)
                ),
            },
        }

    @classmethod
    def procesar_webhook(
        cls,
        config: PasarelaWompiConfig,
        event: dict[str, Any],
        *,
        raw_body: bytes | None = None,
    ) -> dict[str, Any]:
        """Procesa event transaction.updated.

        Verifica firma con llave de eventos.
        """
        event_type = event.get("event") or ""
        if event_type and event_type != "transaction.updated":
            return {"message": "OK", "ignored": True, "event": event_type}

        cls._verificar_firma_evento(config, event)

        data = event.get("data") or {}
        tx = data.get("transaction") or {}
        reference = (tx.get("reference") or "").strip()
        wompi_status = (tx.get("status") or "").upper()
        wompi_id = (tx.get("id") or "").strip()

        if not reference:
            logger.warning("[QrPagoWompi webhook] sin reference")
            return {"message": "OK", "received": True, "matched": False}

        pago = QrPagoWompi.objects.filter(referencia=reference).first()
        if pago is None:
            logger.warning("[QrPagoWompi webhook] referencia desconocida %s", reference)
            return {"message": "OK", "received": True, "matched": False}

        cls._assert_tx_coincide_pago(pago, tx)

        return cls._aplicar_estado_wompi(
            pago,
            wompi_status=wompi_status,
            wompi_id=wompi_id,
            status_message=str(tx.get("status_message") or "")[:500],
            datos=event,
        )

    @classmethod
    def _aplicar_estado_wompi(  # pylint: disable=too-many-arguments
        cls,
        pago: QrPagoWompi,
        *,
        wompi_status: str,
        wompi_id: str,
        status_message: str,
        datos: dict[str, Any] | None,
    ) -> dict[str, Any]:
        nuevo = ESTADO_WOMPI_A_INTERNO.get(wompi_status, QrPagoWompiEstadoChoices.ERROR)
        db_alias = resolve_tenant_db_alias()

        with transaction.atomic(using=db_alias):
            locked = (
                QrPagoWompi.objects.using(db_alias).select_for_update().get(pk=pago.pk)
            )
            if locked.estado == QrPagoWompiEstadoChoices.APROBADO:
                documento = (
                    Documento.objects.using(db_alias)
                    .select_for_update()
                    .get(pk=locked.documento_id)
                )
                if documento.estado_pago != EstadoPagoChoices.PAGADO:
                    cls._registrar_pago_tras_commit_si_tienda(
                        documento,
                        pago=locked,
                        db_alias=db_alias,
                    )
                return {
                    "message": "OK",
                    "received": True,
                    "matched": True,
                    "estado": locked.estado,
                    "idempotent": True,
                }

            locked.wompi_transaction_id = wompi_id or locked.wompi_transaction_id
            locked.status_message = status_message or locked.status_message
            if datos is not None:
                locked.datos_evento = datos
            locked.estado = nuevo

            if nuevo == QrPagoWompiEstadoChoices.APROBADO:
                documento = (
                    Documento.objects.using(db_alias)
                    .select_for_update()
                    .get(pk=locked.documento_id)
                )
                propina_locked = Decimal(str(getattr(locked, "propina", 0) or 0))
                doc_cents = cls._amount_in_cents(documento, propina=propina_locked)
                if int(locked.amount_in_cents) != doc_cents:
                    raise QrPagoValidationError(
                        detail={
                            "message": "Monto del pedido no coincide con el cobro",
                            "errors": [
                                {
                                    "code": "QRPAGO_030",
                                    "message": (
                                        "El total del documento cambió respecto "
                                        "al checkout Wompi. No se confirma el pago."
                                    ),
                                    "field": "amount_in_cents",
                                }
                            ],
                        }
                    )
                locked.aprobado_en = timezone.now()
                locked.save(
                    update_fields=[
                        "wompi_transaction_id",
                        "status_message",
                        "datos_evento",
                        "estado",
                        "aprobado_en",
                        "updated_at",
                    ]
                )
                if PosItemDocumentoService.documento_es_tienda_virtual(documento):
                    cls._programar_registro_pago_tienda_virtual(
                        pago_id=locked.pk,
                        documento_id=documento.pk,
                        db_alias=db_alias,
                    )
                else:
                    cls._marcar_documento_pagado_y_notificar(locked)
            else:
                locked.save(
                    update_fields=[
                        "wompi_transaction_id",
                        "status_message",
                        "datos_evento",
                        "estado",
                        "updated_at",
                    ]
                )
                if nuevo in (
                    QrPagoWompiEstadoChoices.RECHAZADO,
                    QrPagoWompiEstadoChoices.ERROR,
                    QrPagoWompiEstadoChoices.CANCELADO,
                ):
                    documento_fail = (
                        Documento.objects.using(db_alias)
                        .select_for_update()
                        .get(pk=locked.documento_id)
                    )
                    cls._liberar_pedido_a_caja_si_plan_b(documento_fail)

        return {
            "message": "OK",
            "received": True,
            "matched": True,
            "estado": nuevo,
            "referencia": pago.referencia,
        }

    @classmethod
    def _resolver_forma_pago_qr(cls):
        from ewoa.pos_qr.services.qr_settings import get_forma_pago_qr

        return get_forma_pago_qr()

    @classmethod
    def _programar_registro_pago_tienda_virtual(
        cls,
        *,
        pago_id: int,
        documento_id: int,
        db_alias: str,
    ) -> None:
        """
        pagar_documento + sync usuario rompen con pgbouncer si corren dentro del
        atomic del lock de QrPagoWompi; se ejecuta tras commit del atomic.
        """

        def _registrar_despues_de_commit() -> None:
            pago_row = QrPagoWompi.objects.using(db_alias).filter(pk=pago_id).first()
            if pago_row is None:
                return
            documento = (
                Documento.objects.using(db_alias).filter(pk=documento_id).first()
            )
            if documento is None:
                return
            if documento.estado_pago == EstadoPagoChoices.PAGADO:
                return
            cls._registrar_pago_caja_forma_qr(documento, pago=pago_row)

        transaction.on_commit(_registrar_despues_de_commit, using=db_alias)

    @classmethod
    def _registrar_pago_tras_commit_si_tienda(
        cls,
        documento: Documento,
        *,
        pago: QrPagoWompi,
        db_alias: str,
    ) -> None:
        if PosItemDocumentoService.documento_es_tienda_virtual(documento):
            cls._programar_registro_pago_tienda_virtual(
                pago_id=pago.pk,
                documento_id=documento.pk,
                db_alias=db_alias,
            )
            return
        cls._registrar_pago_caja_forma_qr(documento, pago=pago)

    @classmethod
    def _registrar_pago_caja_forma_qr(
        cls, documento: Documento, *, pago: QrPagoWompi
    ) -> None:
        """Cierra el documento en caja con forma de pago «QR».

        Deja la edición abierta para que siga en Touch hasta «Cerrar».
        """
        if documento.estado_pago == EstadoPagoChoices.PAGADO:
            return

        if PosItemDocumentoService.documento_es_tienda_virtual(documento):
            from ewoa.facturacion_qr.services.facturacion_qr_pago_post_service import (
                registrar_pago_tienda_virtual_aprobado,
            )

            registrar_pago_tienda_virtual_aprobado(documento, pago)
            return

        forma = cls._resolver_forma_pago_qr()
        if forma is None:
            raise QrPagoConfigError(
                detail={
                    "message": "Falta forma de pago QR",
                    "errors": [
                        {
                            "code": "QRPAGO_031",
                            "message": (
                                "Debe existir una forma de pago activa «QR» "
                                "para registrar el cobro en caja."
                            ),
                            "field": "forma_pago",
                        }
                    ],
                }
            )

        from ewoa.core.middleware import get_current_empresa
        from ewoa.inventory.services.documento_services import DocumentoService
        from ewoa.pos_qr.services.qr_actor import get_qr_service_user

        empresa = get_current_empresa()
        empresa_id = getattr(empresa, "id", None)
        if not empresa_id:
            raise QrPagoConfigError(
                detail={
                    "message": "Sin empresa en contexto",
                    "errors": [
                        {
                            "code": "QRPAGO_032",
                            "message": "No se pudo registrar el pago en caja",
                            "field": "empresa",
                        }
                    ],
                }
            )

        user = get_qr_service_user(empresa_id=empresa_id)
        propina = Decimal(str(getattr(pago, "propina", 0) or 0))
        doc_total = (documento.tot_gran_total or Decimal("0")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if doc_total <= 0:
            raise QrPagoValidationError(
                detail={
                    "message": "Monto de pago inválido",
                    "errors": [
                        {
                            "code": "QRPAGO_003",
                            "message": "El total del documento debe ser mayor a cero",
                            "field": "amount_in_cents",
                        }
                    ],
                }
            )

        DocumentoService.pagar_documento(
            user,
            documento.id,
            {
                "pagos": [
                    {
                        "forma_pago": forma.id,
                        "valor_pago": str(doc_total),
                        "propina": float(propina),
                    }
                ]
            },
            request=None,
        )
        # pagar_documento cierra edición; la reabrimos para el flujo Touch + Cerrar.
        documento.refresh_from_db()
        documento.estado_edicion = EstadoEdicionChoices.EN_EDICION
        documento.qr_pagado = True
        documento.qr_pending_review = True
        documento.qr_awaiting_payment = False
        documento.save(
            update_fields=[
                "estado_edicion",
                "qr_pagado",
                "qr_pending_review",
                "qr_awaiting_payment",
                "updated_at",
            ]
        )

    @classmethod
    def _marcar_documento_pagado_y_notificar(cls, pago: QrPagoWompi) -> None:
        documento = Documento.objects.select_for_update().get(pk=pago.documento_id)
        if PosItemDocumentoService.documento_es_tienda_virtual(documento):
            # Tienda virtual: sin mesa ni Touch; la notificación la envía su servicio.
            cls._registrar_pago_caja_forma_qr(documento, pago=pago)
            return
        if documento.mesa_id != pago.mesa_id:
            raise QrPagoValidationError(
                detail={
                    "message": "Inconsistencia mesa/documento",
                    "errors": [
                        {
                            "code": "QRPAGO_005",
                            "message": "El pago no corresponde a la mesa del documento",
                            "field": "mesa",
                        }
                    ],
                }
            )

        documento.qr_awaiting_payment = False
        documento.qr_pagado = True
        documento.qr_pending_review = True
        documento.qr_last_order_at = timezone.now()
        documento.save(
            update_fields=[
                "qr_awaiting_payment",
                "qr_pagado",
                "qr_pending_review",
                "qr_last_order_at",
            ]
        )

        try:
            cls._registrar_pago_caja_forma_qr(documento, pago=pago)
        except Exception:
            logger.exception(
                "[QrPagoWompi] fallo al registrar pago caja forma QR doc=%s",
                documento.id,
            )
            raise

        from ewoa.core.middleware import get_current_empresa
        from ewoa.core.services.notification_service import (
            enviar_qr_new_order_empresa,
            enviar_qr_table_updated_empresa,
        )

        empresa = get_current_empresa()
        empresa_id = getattr(empresa, "id", None)
        if not empresa_id:
            logger.warning(
                "[QrPagoWompi] sin empresa en contexto al notificar doc=%s",
                documento.id,
            )
            return

        mesa_nombre = ""
        if documento.mesa_id and documento.mesa:
            mesa_nombre = documento.mesa.descripcion or ""

        items_count = documento.documentos_items.count()
        enviar_qr_new_order_empresa(
            empresa_id,
            documento_id=documento.id,
            mesa_id=pago.mesa_id,
            mesa_nombre=mesa_nombre,
            pending_review=True,
            items_count=items_count,
            qr_pagado=True,
        )
        enviar_qr_table_updated_empresa(
            empresa_id,
            mesa_id=pago.mesa_id,
            mesa_nombre=mesa_nombre,
            documento_id=documento.id,
            pending_review=True,
            qr_pagado=True,
        )

    @classmethod
    def _get_documento_para_pago(
        cls, *, documento_id: int, mesa_id: int, token: str
    ) -> Documento:
        try:
            documento = Documento.objects.get(pk=documento_id)
        except Documento.DoesNotExist as exc:
            raise QrPagoNotFoundError(
                detail={
                    "message": "Pedido no encontrado",
                    "errors": [
                        {
                            "code": "QRPAGO_404",
                            "message": "No existe ese documento",
                            "field": "documento_id",
                        }
                    ],
                }
            ) from exc

        if (mesa_id or 0) > 0:
            if documento.mesa_id != mesa_id:
                raise QrPagoValidationError(
                    detail={
                        "message": "Pedido de otra mesa",
                        "errors": [
                            {
                                "code": "QRPAGO_005",
                                "message": (
                                    "Este pedido no pertenece "
                                    "a la mesa de este código QR"
                                ),
                                "field": "documento_id",
                            }
                        ],
                    }
                )
        elif documento.mesa_id:
            raise QrPagoValidationError(
                detail={
                    "message": "Pedido no pertenece a esta tienda",
                    "errors": [
                        {
                            "code": "QRPAGO_005",
                            "message": "Documento asociado a otra mesa o canal",
                            "field": "documento_id",
                        }
                    ],
                }
            )
        else:
            if not PosItemDocumentoService.documento_pertenece_token_tienda(
                documento, token
            ):
                raise QrPagoValidationError(
                    detail={
                        "message": "Pedido no pertenece a esta sesión",
                        "errors": [
                            {
                                "code": "QRPAGO_005",
                                "message": (
                                    "El documento no coincide " "con el token de tienda"
                                ),
                                "field": "documento_id",
                            }
                        ],
                    }
                )

        if documento.anulado:
            raise QrPagoValidationError(
                detail={
                    "message": "Pedido anulado",
                    "errors": [
                        {
                            "code": "QRPAGO_006",
                            "message": "El pedido fue anulado",
                            "field": "documento_id",
                        }
                    ],
                }
            )

        if documento.estado_edicion != EstadoEdicionChoices.EN_EDICION:
            raise QrPagoValidationError(
                detail={
                    "message": "Pedido cerrado",
                    "errors": [
                        {
                            "code": "QRPAGO_007",
                            "message": "El pedido ya no admite pago desde el QR",
                            "field": "documento_id",
                        }
                    ],
                }
            )

        # El token debe coincidir con algún intento previo o ser el de la sesión actual.
        # Si ya hay pagos, exigir que el token sea el mismo de la mesa (sesión válida).
        _ = token  # validado vía QrTokenResolver → misma mesa
        return documento

    @classmethod
    def _sync_pagos_pendientes_documento(cls, documento_id: int) -> None:
        """
        Consulta Wompi por intentos PENDIENTE antes de un nuevo checkout.
        """
        pendientes = QrPagoWompi.objects.filter(
            documento_id=documento_id,
            estado=QrPagoWompiEstadoChoices.PENDIENTE,
        ).order_by("-id")
        for pago in pendientes:
            try:
                cls._sync_transaccion_desde_api(pago)
            except QrPagoValidationError:
                logger.info(
                    "[QrPagoWompi] sync pendiente %s omitido al reintentar checkout",
                    pago.referencia,
                )

    @staticmethod
    def _amount_in_cents(
        documento: Documento,
        *,
        propina: Decimal | None = None,
    ) -> int:
        total = documento.tot_gran_total or Decimal("0")
        if propina and propina > 0:
            total += propina
        cents = (total * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return int(cents)

    @staticmethod
    def _nueva_referencia(empresa_id: int, documento_id: int) -> str:
        short = uuid.uuid4().hex[:12]
        ref = f"QR{empresa_id}-{documento_id}-{short}"
        return ref[:64]

    @staticmethod
    def _firma_integridad(
        *,
        referencia: str,
        amount_in_cents: int,
        currency: str,
        secret: str,
    ) -> str:
        cadena = f"{referencia}{amount_in_cents}{currency}{secret}"
        return hashlib.sha256(cadena.encode("utf-8")).hexdigest()

    @classmethod
    def _verificar_firma_evento(
        cls, config: PasarelaWompiConfig, event: dict[str, Any]
    ) -> None:
        events_secret = (config.obtener_llave_eventos() or "").strip()
        if not events_secret:
            raise QrPagoConfigError(
                detail={
                    "message": "Sin llave de eventos",
                    "errors": [
                        {
                            "code": "QRPAGO_012",
                            "message": "Configure la llave de eventos Wompi",
                            "field": "llave_eventos",
                        }
                    ],
                }
            )

        signature = event.get("signature") or {}
        checksum = (signature.get("checksum") or "").strip().lower()
        properties = signature.get("properties") or []
        timestamp = event.get("timestamp")
        if not checksum or not properties or timestamp is None:
            raise QrPagoFirmaInvalidaError(
                detail={
                    "message": "Firma de evento inválida",
                    "errors": [
                        {
                            "code": "QRPAGO_401",
                            "message": "Faltan datos de firma en el webhook",
                        }
                    ],
                }
            )

        data = event.get("data") or {}
        partes: list[str] = []
        for prop in properties:
            partes.append(str(cls._nested_get(data, str(prop))))
        cadena = "".join(partes) + str(timestamp) + events_secret
        esperado = hashlib.sha256(cadena.encode("utf-8")).hexdigest().lower()
        if esperado != checksum:
            raise QrPagoFirmaInvalidaError(
                detail={
                    "message": "Firma de evento inválida",
                    "errors": [
                        {
                            "code": "QRPAGO_401",
                            "message": "Checksum Wompi no coincide",
                        }
                    ],
                }
            )

    @staticmethod
    def _nested_get(data: dict, dotted: str) -> Any:
        cur: Any = data
        for part in dotted.split("."):
            if not isinstance(cur, dict):
                return ""
            cur = cur.get(part)
            if cur is None:
                return ""
        return cur

    @classmethod
    def adjuntar_transaccion(
        cls,
        token: str,
        referencia: str,
        wompi_transaction_id: str,
        *,
        mesa_id_override: int | None = None,
    ) -> dict[str, Any]:
        """
        Guarda el id de transacción del widget y consulta estado en Wompi.
        """
        if mesa_id_override is not None:
            from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
                FacturacionQrTokenResolver,
            )

            FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
            mesa_id = int(mesa_id_override)
        else:
            ctx = QrTokenResolver.resolve(token, bind_tenant=True, public=True)
            mesa_id = ctx.mesa_id
        pago = QrPagoWompi.objects.filter(referencia=referencia).first()
        if pago is None:
            raise QrPagoNotFoundError(
                detail={
                    "message": "Referencia de pago no encontrada",
                    "errors": [
                        {
                            "code": "QRPAGO_404",
                            "message": "No existe ese intento de pago",
                            "field": "referencia",
                        }
                    ],
                }
            )
        if pago.token != token or pago.mesa_id != mesa_id:
            raise QrPagoValidationError(
                detail={
                    "message": "Pago no pertenece a esta mesa",
                    "errors": [
                        {
                            "code": "QRPAGO_005",
                            "message": "La referencia no corresponde a esta mesa",
                            "field": "referencia",
                        }
                    ],
                }
            )
        tx_id = (wompi_transaction_id or "").strip()
        if tx_id:
            pago.wompi_transaction_id = tx_id[:64]
            pago.save(update_fields=["wompi_transaction_id", "updated_at"])
        cls._sync_transaccion_desde_api(pago)
        pago.refresh_from_db()
        pago.documento.refresh_from_db()
        return {
            "message": "Estado de pago",
            "data": cls._serializar_estado(
                pago.documento,
                pago,
                ya_pagado=bool(pago.documento.qr_pagado),
            ),
        }

    @classmethod
    def _sync_transaccion_desde_api(cls, pago: QrPagoWompi) -> None:
        config = PasarelaWompiConfigService.get_or_none()
        if not config:
            return
        privada = config.obtener_llave_privada()
        if not privada:
            return
        base = (
            WOMPI_BASE.get(config.ambiente) or WOMPI_BASE[AmbienteWompiChoices.SANDBOX]
        )
        headers = {"Authorization": f"Bearer {privada}"}
        url = (
            f"{base}/transactions/{pago.wompi_transaction_id}"
            if pago.wompi_transaction_id
            else f"{base}/transactions"
        )
        params = None if pago.wompi_transaction_id else {"reference": pago.referencia}
        try:
            resp = requests.get(url, headers=headers, timeout=12, params=params)
        except requests.RequestException as exc:
            logger.warning("[QrPagoWompi] sync API error: %s", exc)
            return
        if resp.status_code >= 400:
            return
        body = resp.json() if resp.content else {}
        if not isinstance(body, dict):
            return
        data = body.get("data")
        tx: dict[str, Any] | None = None
        if isinstance(data, dict):
            tx = data
        elif isinstance(data, list) and data:
            first = data[0]
            tx = first if isinstance(first, dict) else None
        if not tx:
            return
        cls._assert_tx_coincide_pago(pago, tx)
        cls._aplicar_estado_wompi(
            pago,
            wompi_status=(tx.get("status") or "").upper(),
            wompi_id=str(tx.get("id") or pago.wompi_transaction_id),
            status_message=str(tx.get("status_message") or "")[:500],
            datos={"source": "api_poll", "data": {"transaction": tx}},
        )

    @classmethod
    def _assert_tx_coincide_pago(cls, pago: QrPagoWompi, tx: dict[str, Any]) -> None:
        """
        Impide aplicar una transacción Wompi de otro cobro (fraude).
        """
        ref = str(tx.get("reference") or "").strip()
        if ref and ref != pago.referencia:
            raise QrPagoValidationError(
                detail={
                    "message": "Transacción no corresponde al cobro",
                    "errors": [
                        {
                            "code": "QRPAGO_033",
                            "message": (
                                "La referencia Wompi no coincide con este intento "
                                "de pago QR"
                            ),
                            "field": "reference",
                        }
                    ],
                }
            )

        amount_raw = tx.get("amount_in_cents")
        if amount_raw is not None and amount_raw != "":
            try:
                amount_i = int(amount_raw)
            except (TypeError, ValueError) as exc:
                raise QrPagoValidationError(
                    detail={
                        "message": "Monto de transacción inválido",
                        "errors": [
                            {
                                "code": "QRPAGO_034",
                                "message": "amount_in_cents Wompi no es numérico",
                                "field": "amount_in_cents",
                            }
                        ],
                    }
                ) from exc
            if amount_i != int(pago.amount_in_cents):
                raise QrPagoValidationError(
                    detail={
                        "message": "Monto de transacción no coincide",
                        "errors": [
                            {
                                "code": "QRPAGO_035",
                                "message": (
                                    "El monto cobrado en Wompi no coincide con "
                                    "el del checkout QR"
                                ),
                                "field": "amount_in_cents",
                            }
                        ],
                    }
                )

        currency = str(tx.get("currency") or "").strip().upper()
        if currency and currency != str(pago.currency or "COP").upper():
            raise QrPagoValidationError(
                detail={
                    "message": "Moneda de transacción no coincide",
                    "errors": [
                        {
                            "code": "QRPAGO_036",
                            "message": "La moneda Wompi no coincide con el checkout",
                            "field": "currency",
                        }
                    ],
                }
            )

    @classmethod
    def _liberar_pedido_a_caja_si_plan_b(  # pylint: disable=too-many-return-statements
        cls, documento: Documento
    ) -> bool:
        """Si el comensal agotó intentos Wompi (plan B), el pedido pasa al Touch como QR
        normal pendiente de cobro en caja.

        - ``qr_awaiting_payment`` → False (ya no oculto)
        - ``qr_pending_review`` → True (visible / toast)
        - ``qr_pagado`` se mantiene False (cobra caja)

        Idempotente: si ya está liberado, no re-notifica.
        """
        from ewoa.inventory.models.documentos import OrigenChoices

        if PosItemDocumentoService.documento_es_tienda_virtual(documento):
            return False

        if documento.qr_pagado:
            return False
        intentos = cls._contar_intentos_fallidos(documento.id)
        if intentos < QR_PAGO_MAX_INTENTOS_FALLIDOS:
            return False

        if documento.qr_pending_review and not documento.qr_awaiting_payment:
            return True

        db_alias = resolve_tenant_db_alias()
        with transaction.atomic(using=db_alias):
            locked = (
                Documento.objects.using(db_alias)
                .select_for_update()
                .get(pk=documento.pk)
            )
            if locked.qr_pagado:
                return False
            if locked.qr_pending_review and not locked.qr_awaiting_payment:
                return True

            locked.origen = OrigenChoices.QR
            locked.qr_pending_review = True
            locked.qr_awaiting_payment = False
            locked.qr_last_order_at = timezone.now()
            locked.save(
                update_fields=[
                    "origen",
                    "qr_pending_review",
                    "qr_awaiting_payment",
                    "qr_last_order_at",
                ]
            )

        cls._notificar_pedido_qr_caja(locked)
        return True

    @classmethod
    def _notificar_pedido_qr_caja(cls, documento: Documento) -> None:
        """
        Toast Touch: mismo evento que pedido QR sin pago en línea.
        """
        from ewoa.core.middleware import get_current_empresa
        from ewoa.core.services.notification_service import (
            enviar_qr_new_order_empresa,
            enviar_qr_table_updated_empresa,
        )

        empresa = get_current_empresa()
        empresa_id = getattr(empresa, "id", None)
        if not empresa_id:
            logger.warning(
                "[QrPagoWompi] plan B sin empresa al notificar doc=%s",
                documento.id,
            )
            return

        mesa_nombre = ""
        mesa_id = documento.mesa_id or 0
        if documento.mesa_id and documento.mesa:
            mesa_nombre = documento.mesa.descripcion or ""

        items_count = documento.documentos_items.count()
        enviar_qr_new_order_empresa(
            empresa_id,
            documento_id=documento.id,
            mesa_id=mesa_id,
            mesa_nombre=mesa_nombre,
            pending_review=True,
            items_count=items_count,
            qr_pagado=False,
        )
        enviar_qr_table_updated_empresa(
            empresa_id,
            mesa_id=mesa_id,
            mesa_nombre=mesa_nombre,
            documento_id=documento.id,
            pending_review=True,
            qr_pagado=False,
        )

    @staticmethod
    def _pedido_qr_expirado(documento: Documento) -> bool:
        from datetime import timedelta

        ref = getattr(documento, "qr_last_order_at", None) or documento.created_at
        if not ref:
            return False
        limite = timezone.now() - timedelta(minutes=QR_CARRITO_EXPIRACION_MINUTOS)
        return ref < limite

    @staticmethod
    def _contar_intentos_fallidos(documento_id: int) -> int:
        return QrPagoWompi.objects.filter(
            documento_id=documento_id,
            estado__in=[
                QrPagoWompiEstadoChoices.RECHAZADO,
                QrPagoWompiEstadoChoices.ERROR,
                QrPagoWompiEstadoChoices.CANCELADO,
            ],
        ).count()

    @staticmethod
    def _serializar_estado(
        documento: Documento,
        pago: QrPagoWompi | None,
        *,
        ya_pagado: bool,
    ) -> dict[str, Any]:
        intentos_fallidos = QrPagoWompiService._contar_intentos_fallidos(documento.id)
        return {
            "documento_id": documento.id,
            "awaiting_payment": bool(documento.qr_awaiting_payment),
            "pagado": bool(documento.qr_pagado or ya_pagado),
            "pending_review": bool(documento.qr_pending_review),
            "gran_total": str(documento.tot_gran_total or 0),
            "referencia": pago.referencia if pago else None,
            "estado": pago.estado if pago else None,
            "status_message": pago.status_message if pago else "",
            "wompi_transaction_id": pago.wompi_transaction_id if pago else "",
            "intentos_fallidos": intentos_fallidos,
            "plan_b_caja": intentos_fallidos >= QR_PAGO_MAX_INTENTOS_FALLIDOS,
            "expirado": QrPagoWompiService._pedido_qr_expirado(documento),
        }
