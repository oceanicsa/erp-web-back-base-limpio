"""Convierte pedidos WooCommerce en documentos de inventario del ERP."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ewoa.common.models.tercero import Tercero, TerceroEmail, TipoDeIdentificacion
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import (
    TipoDocumento,
    TipoDocumentoValorPredeterminado,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.woocommerce.errors import WooCommerceConfigError, WooCommerceSyncError
from ewoa.woocommerce.models.connection import EcommerceConnection
from ewoa.woocommerce.order_trace import OrderWebhookTrace
from ewoa.woocommerce.services.woocommerce_actor import get_woocommerce_service_user

DOCUMENTO_EXTERNO_PREFIX = "WC-"
DEFAULT_TIPO_OPERACION_DIAN_ID = 5


class _InitialDataSerializer:
    """Adaptador mínimo para servicios que esperan ``serializer.initial_data``."""

    def __init__(self, data: Dict[str, Any]) -> None:
        self.initial_data = data


class OrderImportService:
    """Importación idempotente de pedidos Woo → documento + líneas."""

    @classmethod
    def documento_externo_ref(cls, order_id: int | str) -> str:
        return f"{DOCUMENTO_EXTERNO_PREFIX}{order_id}"

    @classmethod
    def importar_pedido(
        cls,
        payload: Dict[str, Any],
        conn: EcommerceConnection,
        *,
        trace: Optional[OrderWebhookTrace] = None,
    ) -> Dict[str, Any]:
        order_id = payload.get("id")
        trace = trace or OrderWebhookTrace(order_id=order_id)
        trace.order_id = order_id

        if order_id is None:
            trace.error("Payload sin id de pedido")
            raise WooCommerceSyncError(
                detail={
                    "message": "Pedido WooCommerce sin identificador",
                    "errors": [{"code": "WC_ORD_001", "field": "id"}],
                }
            )

        tipo_id, bodega = cls._validar_parametros_conexion(conn, trace=trace)
        raw_lines = payload.get("line_items") or []
        trace.step("Parseando líneas", line_items_count=len(raw_lines))
        lineas, parse_diag = cls._parse_line_items(raw_lines, trace=trace)
        trace.step(
            "Líneas resueltas",
            lineas_validas=len(lineas),
            skus_sin_match=parse_diag.get("skus_sin_match"),
            sin_sku=parse_diag.get("sin_sku"),
        )
        if not lineas:
            trace.error("Sin líneas importables", **parse_diag)
            raise WooCommerceSyncError(
                detail={
                    "message": "El pedido no tiene líneas con SKU válido",
                    "errors": [{"code": "WC_ORD_002", "field": "line_items"}],
                }
            )

        user = get_woocommerce_service_user()
        trace.step("Usuario de servicio", user_id=user.id, username=user.username)
        db_alias = resolve_tenant_db_alias(user)
        ref = cls.documento_externo_ref(order_id)
        trace.step("Referencia documento", documento_externo=ref, db_alias=db_alias)

        with transaction.atomic(using=db_alias):
            existente = (
                Documento.objects.using(db_alias)
                .select_for_update()
                .filter(documento_externo=ref)
                .first()
            )
            if existente:
                trace.step(
                    "Documento ya existía (idempotente)",
                    documento_id=existente.id,
                )
                return cls._respuesta_documento(
                    existente,
                    order_id=order_id,
                    items_count=existente.documentos_items.count(),
                    idempotent=True,
                )

            tipo_doc = TipoDocumento.objects.using(db_alias).get(pk=tipo_id)
            tercero_id = cls._resolver_tercero_id(
                tipo_doc,
                payload,
                payload.get("billing") or {},
                trace=trace,
            )
            trace.step("Tercero resuelto", tercero_id=tercero_id)
            fecha_doc = cls._fecha_pedido(payload)
            observaciones = cls._observaciones(payload, order_id)

            cabecera: Dict[str, Any] = {
                "tipo_de_documento": tipo_id,
                "prefijo": bodega.prefijo,
                "fecha": fecha_doc.isoformat(),
                "documento_externo": ref,
                "observaciones": observaciones,
            }
            if tercero_id:
                cabecera["tercero"] = tercero_id
            if tipo_doc.es_documento_electronico:
                cabecera["info_electronica"] = {
                    "tipo_operacion_dian": DEFAULT_TIPO_OPERACION_DIAN_ID,
                }

            trace.step(
                "Creando cabecera documento",
                tipo_de_documento=tipo_id,
                prefijo=bodega.prefijo,
                fecha=str(fecha_doc),
            )
            doc_result = DocumentoService.crear_documento(
                user, _InitialDataSerializer(cabecera)
            )
            documento_id = doc_result.get("data", {}).get("id")
            trace.step("Cabecera creada", documento_id=documento_id)
            if not documento_id:
                raise WooCommerceSyncError(
                    detail={
                        "message": "No se pudo crear la cabecera del documento",
                        "errors": [{"code": "WC_ORD_003", "field": "documento"}],
                    }
                )

            items_creados = 0
            for producto_id, cantidad, precio, nombre in lineas:
                trace.step(
                    "Agregando ítem",
                    producto_id=producto_id,
                    cantidad=str(cantidad),
                    precio_unitario=str(precio),
                )
                item_payload = {
                    "documento": documento_id,
                    "bodega": bodega.id,
                    "producto": producto_id,
                    "cantidad": str(cantidad),
                    "precio_unitario": str(precio),
                }
                if nombre:
                    item_payload["observacion"] = nombre[:250]
                DocumentoItemService.crear_item(
                    user, _InitialDataSerializer(item_payload)
                )
                items_creados += 1

            documento = Documento.objects.using(db_alias).get(pk=documento_id)
            return cls._respuesta_documento(
                documento,
                order_id=order_id,
                items_count=items_creados,
                idempotent=False,
            )

    @classmethod
    def _validar_parametros_conexion(
        cls,
        conn: EcommerceConnection,
        *,
        trace: Optional[OrderWebhookTrace] = None,
    ) -> Tuple[int, Bodega]:
        tipo_id = conn.pedido_tipo_documento_id
        bodega_id = conn.pedido_bodega_id
        if trace:
            trace.step(
                "Parámetros conexión pedido",
                pedido_tipo_documento_id=tipo_id,
                pedido_bodega_id=bodega_id,
            )
        if not tipo_id or not bodega_id:
            if trace:
                trace.error("Faltan tipo documento o bodega en conexión")
            raise WooCommerceConfigError(
                detail={
                    "message": "Faltan parámetros de pedido en la conexión e-commerce",
                    "errors": [
                        {
                            "code": "WC_ORD_004",
                            "message": "Configure tipo de documento y bodega para pedidos Woo",
                            "field": "pedido_tipo_documento_id",
                        }
                    ],
                }
            )

        if not TipoDocumento.objects.filter(pk=tipo_id, activo=True).exists():
            raise WooCommerceConfigError(
                detail={
                    "message": "El tipo de documento configurado no existe o está inactivo",
                    "errors": [
                        {"code": "WC_ORD_005", "field": "pedido_tipo_documento_id"}
                    ],
                }
            )

        try:
            bodega = Bodega.objects.get(pk=bodega_id, activo=True)
        except Bodega.DoesNotExist as exc:
            raise WooCommerceConfigError(
                detail={
                    "message": "La bodega configurada no existe o está inactiva",
                    "errors": [{"code": "WC_ORD_006", "field": "pedido_bodega_id"}],
                }
            ) from exc

        if not bodega.prefijo:
            raise WooCommerceConfigError(
                detail={
                    "message": "La bodega no tiene prefijo configurado",
                    "errors": [{"code": "WC_ORD_007", "field": "pedido_bodega_id"}],
                }
            )

        return tipo_id, bodega

    @classmethod
    def _parse_line_items(
        cls,
        line_items: List[Dict[str, Any]],
        *,
        trace: Optional[OrderWebhookTrace] = None,
    ) -> Tuple[List[Tuple[int, Decimal, Decimal, Optional[str]]], Dict[str, Any]]:
        resultado: List[Tuple[int, Decimal, Decimal, Optional[str]]] = []
        skus_faltantes: List[str] = []
        sin_sku: List[str] = []

        for line in line_items:
            sku = (line.get("sku") or "").strip()
            if not sku:
                nombre = line.get("name") or "sin nombre"
                sin_sku.append(str(nombre))
                skus_faltantes.append(str(nombre))
                continue

            try:
                cantidad = Decimal(str(line.get("quantity") or 0))
            except (InvalidOperation, TypeError):
                cantidad = Decimal("0")
            if cantidad <= 0:
                continue

            precio_raw = line.get("price")
            if precio_raw in (None, ""):
                total = Decimal(str(line.get("total") or 0))
                precio = total / cantidad if cantidad else Decimal("0")
            else:
                precio = Decimal(str(precio_raw))

            if precio <= 0:
                continue

            producto = (
                Producto.objects.filter(codigo=sku, activo=True).only("id").first()
            )
            if not producto:
                skus_faltantes.append(sku)
                continue

            nombre = (line.get("name") or "").strip() or None
            resultado.append((producto.id, cantidad, precio, nombre))

        diag = {
            "skus_sin_match": skus_faltantes[:20],
            "sin_sku": sin_sku[:20],
            "lineas_ok": len(resultado),
        }
        if trace and (skus_faltantes or sin_sku):
            trace.warning("Algunas líneas no se importaron", **diag)

        if skus_faltantes and not resultado:
            raise WooCommerceSyncError(
                detail={
                    "message": "Ningún producto del pedido coincide con el ERP (código/SKU)",
                    "errors": [
                        {
                            "code": "WC_ORD_008",
                            "field": "line_items",
                            "skus": skus_faltantes[:20],
                        }
                    ],
                }
            )

        return resultado, diag

    @classmethod
    def _resolver_tercero_id(
        cls,
        tipo_documento: TipoDocumento,
        payload: Dict[str, Any],
        billing: Dict[str, Any],
        *,
        trace: Optional[OrderWebhookTrace] = None,
    ) -> Optional[int]:
        identificacion_checkout = cls._extraer_identificacion_desde_payload(
            payload, billing
        )
        email = (billing.get("email") or "").strip()
        if trace:
            trace.step(
                "Buscando tercero",
                identificacion=identificacion_checkout or None,
                billing_email=email or None,
            )

        if identificacion_checkout:
            tercero = (
                Tercero.objects.filter(identificacion__iexact=identificacion_checkout)
                .order_by("-activo", "id")
                .first()
            )
            if tercero:
                if not tercero.activo:
                    tercero.activo = True
                    tercero.save(update_fields=["activo"])
                cls._actualizar_tercero_desde_checkout(
                    tercero,
                    billing=billing,
                    payload=payload,
                    trace=trace,
                )
                if email:
                    TerceroEmail.objects.get_or_create(
                        tercero=tercero,
                        email=email,
                        defaults={
                            "envio_informes": True,
                            "envio_factura_electronica": True,
                        },
                    )
                if trace:
                    trace.step(
                        "Tercero por identificación checkout", tercero_id=tercero.id
                    )
                return tercero.id

            tercero_por_nombre = cls._buscar_tercero_por_descripcion_checkout(billing)
            if tercero_por_nombre:
                cls._actualizar_tercero_desde_checkout(
                    tercero_por_nombre,
                    billing=billing,
                    payload=payload,
                    trace=trace,
                )
                if email:
                    TerceroEmail.objects.get_or_create(
                        tercero=tercero_por_nombre,
                        email=email,
                        defaults={
                            "envio_informes": True,
                            "envio_factura_electronica": True,
                        },
                    )
                if trace:
                    trace.step(
                        "Tercero existente por nombre (descripción)",
                        tercero_id=tercero_por_nombre.id,
                    )
                return tercero_por_nombre.id

            tercero_nuevo = cls._crear_tercero_desde_pedido(
                billing=billing,
                payload=payload,
                email=email,
                trace=trace,
            )
            if tercero_nuevo:
                if trace:
                    trace.step(
                        "Tercero creado desde pedido", tercero_id=tercero_nuevo.id
                    )
                return tercero_nuevo.id
        elif trace:
            trace.warning(
                "Pedido sin oceanic_cliente_nit; no se busca tercero por email"
            )

        try:
            pred = TipoDocumentoValorPredeterminado.objects.get(
                tipo_documento=tipo_documento
            )
            if (
                pred.tercero_id
                and Tercero.objects.filter(pk=pred.tercero_id, activo=True).exists()
            ):
                if trace:
                    trace.step(
                        "Tercero predeterminado tipo documento",
                        tercero_id=pred.tercero_id,
                    )
                return pred.tercero_id
        except TipoDocumentoValorPredeterminado.DoesNotExist:
            if trace:
                trace.step("Sin valores predeterminados para tipo documento")

        if tipo_documento.cab_req_tercero == 1:
            if trace:
                trace.error("Tercero obligatorio no resuelto")
            raise WooCommerceSyncError(
                detail={
                    "message": "No se pudo determinar el tercero del pedido",
                    "errors": [
                        {
                            "code": "WC_ORD_009",
                            "field": "tercero",
                            "solution": (
                                "Registre el cliente en el ERP con el mismo e-mail del pedido, "
                                "o configure un tercero predeterminado en el tipo de documento"
                            ),
                        }
                    ],
                }
            )
        return None

    @classmethod
    def _crear_tercero_desde_pedido(
        cls,
        *,
        billing: Dict[str, Any],
        payload: Dict[str, Any],
        email: str,
        trace: Optional[OrderWebhookTrace] = None,
    ) -> Optional[Tercero]:
        tipo_identificacion = cls._resolver_tipo_identificacion_default()
        if not tipo_identificacion:
            if trace:
                trace.warning(
                    "No se pudo crear tercero: sin tipo_identificacion activo"
                )
            return None

        identificacion_base = cls._extraer_identificacion_desde_payload(
            payload, billing
        )
        if identificacion_base:
            if trace:
                trace.step(
                    "Identificación tomada desde checkout",
                    campo="oceanic_cliente_nit",
                    identificacion=identificacion_base,
                )
        else:
            if trace:
                trace.warning(
                    "Checkout sin identificación; no se crea tercero automático"
                )
            return None

        identificacion = identificacion_base
        suffix = 1
        while Tercero.objects.filter(identificacion=identificacion).exists():
            suffix_str = str(suffix)
            identificacion = (
                f"{identificacion_base[: max(1, 20 - len(suffix_str))]}{suffix_str}"
            )
            suffix += 1

        nombre_1 = (billing.get("first_name") or "").strip()[:30] or "CLIENTE"
        apellido_1 = (billing.get("last_name") or "").strip()[:30] or "WEB"
        descripcion = cls._descripcion_desde_billing(
            billing, nombre_1=nombre_1, apellido_1=apellido_1, email=email
        )
        descripcion = cls._descripcion_unica(descripcion, identificacion=identificacion)

        try:
            tercero = Tercero.objects.create(
                identificacion=identificacion,
                tipo_identificacion=tipo_identificacion,
                nombre_1=nombre_1,
                apellido_1=apellido_1,
                descripcion=descripcion,
                direccion=(billing.get("address_1") or "")[:200] or None,
                contacto=(billing.get("phone") or "")[:100] or None,
                es_cliente=True,
                activo=True,
                observaciones=f"Creado automáticamente desde Woo pedido #{payload.get('id')}"[
                    :200
                ],
            )
        except IntegrityError as exc:
            if "descripcion" not in str(exc).lower():
                raise
            existente = Tercero.objects.filter(descripcion__iexact=descripcion).first()
            if existente:
                cls._actualizar_tercero_desde_checkout(
                    existente, billing=billing, payload=payload, trace=trace
                )
                if trace:
                    trace.step(
                        "Tercero reutilizado tras conflicto de descripción",
                        tercero_id=existente.id,
                    )
                return existente
            descripcion = cls._descripcion_unica(
                f"{descripcion[:220]} ({identificacion})", identificacion=identificacion
            )
            tercero = Tercero.objects.create(
                identificacion=identificacion,
                tipo_identificacion=tipo_identificacion,
                nombre_1=nombre_1,
                apellido_1=apellido_1,
                descripcion=descripcion,
                direccion=(billing.get("address_1") or "")[:200] or None,
                contacto=(billing.get("phone") or "")[:100] or None,
                es_cliente=True,
                activo=True,
                observaciones=f"Creado automáticamente desde Woo pedido #{payload.get('id')}"[
                    :200
                ],
            )
        if email:
            TerceroEmail.objects.get_or_create(
                tercero=tercero,
                email=email,
                defaults={
                    "envio_informes": True,
                    "envio_factura_electronica": True,
                },
            )
        return tercero

    @classmethod
    def _resolver_tipo_identificacion_default(cls) -> Optional[TipoDeIdentificacion]:
        preferred_codes = ("13", "31")
        for code in preferred_codes:
            tipo = (
                TipoDeIdentificacion.objects.filter(codigo_dian=code, activo=True)
                .order_by("id")
                .first()
            )
            if tipo:
                return tipo
        return TipoDeIdentificacion.objects.filter(activo=True).order_by("id").first()

    @classmethod
    def _descripcion_desde_billing(
        cls,
        billing: Dict[str, Any],
        *,
        nombre_1: str,
        apellido_1: str,
        email: str,
    ) -> str:
        """Misma convención que Tercero._calcular_descripcion (nombres, luego apellidos)."""
        company = (billing.get("company") or "").strip()
        if company:
            return company[:250]
        partes = [p for p in (nombre_1, apellido_1) if p and p.strip()]
        descripcion = " ".join(partes).strip()
        if not descripcion:
            descripcion = email[:250]
        return descripcion[:250]

    @classmethod
    def _descripcion_unica(cls, descripcion: str, *, identificacion: str) -> str:
        base = (descripcion or "").strip()[:250]
        if not base:
            base = identificacion[:250]
        if not Tercero.objects.filter(descripcion__iexact=base).exists():
            return base
        sufijo = f" ({identificacion})"
        candidata = f"{base[: max(1, 250 - len(sufijo))]}{sufijo}"
        if not Tercero.objects.filter(descripcion__iexact=candidata).exists():
            return candidata
        n = 2
        while n < 100:
            sufijo = f" ({identificacion}-{n})"
            candidata = f"{base[: max(1, 250 - len(sufijo))]}{sufijo}"
            if not Tercero.objects.filter(descripcion__iexact=candidata).exists():
                return candidata
            n += 1
        return identificacion[:250]

    @classmethod
    def _buscar_tercero_por_descripcion_checkout(
        cls, billing: Dict[str, Any]
    ) -> Optional[Tercero]:
        nombre_1 = (billing.get("first_name") or "").strip()[:30]
        apellido_1 = (billing.get("last_name") or "").strip()[:30]
        if not nombre_1 and not apellido_1:
            return None
        descripcion = cls._descripcion_desde_billing(
            billing,
            nombre_1=nombre_1 or "CLIENTE",
            apellido_1=apellido_1 or "WEB",
            email="",
        )
        if not descripcion:
            return None
        return (
            Tercero.objects.filter(descripcion__iexact=descripcion.strip())
            .order_by("-activo", "id")
            .first()
        )

    @classmethod
    def _extraer_identificacion_desde_payload(
        cls,
        payload: Dict[str, Any],
        billing: Dict[str, Any],
    ) -> Optional[str]:
        candidatos: List[str] = []

        billing_nit = (billing.get("oceanic_cliente_nit") or "").strip()
        if billing_nit:
            candidatos.append(billing_nit)

        for meta in payload.get("meta_data") or []:
            if not isinstance(meta, dict):
                continue
            key = (meta.get("key") or "").strip().lower()
            if key != "oceanic_cliente_nit":
                continue
            value = str(meta.get("value") or "").strip()
            if value:
                candidatos.append(value)

        for candidato in candidatos:
            limpio = "".join(ch for ch in candidato if ch.isalnum()).upper()
            if limpio:
                return limpio[:20]
        return None

    @classmethod
    def _actualizar_tercero_desde_checkout(
        cls,
        tercero: Tercero,
        *,
        billing: Dict[str, Any],
        payload: Dict[str, Any],
        trace: Optional[OrderWebhookTrace] = None,
    ) -> None:
        nombre_1 = (billing.get("first_name") or "").strip()[:30]
        apellido_1 = (billing.get("last_name") or "").strip()[:30]
        direccion = (billing.get("address_1") or "").strip()[:200]
        telefono = (billing.get("phone") or "").strip()[:100]
        company = (billing.get("company") or "").strip()[:250]
        nit_checkout = cls._extraer_identificacion_desde_payload(payload, billing)

        update_fields: List[str] = []
        if nombre_1 and tercero.nombre_1 != nombre_1:
            tercero.nombre_1 = nombre_1
            update_fields.append("nombre_1")
        if apellido_1 and tercero.apellido_1 != apellido_1:
            tercero.apellido_1 = apellido_1
            update_fields.append("apellido_1")
        if direccion and tercero.direccion != direccion:
            tercero.direccion = direccion
            update_fields.append("direccion")
        if telefono and tercero.contacto != telefono:
            tercero.contacto = telefono
            update_fields.append("contacto")
        if company and tercero.descripcion != company:
            tercero.descripcion = company
            update_fields.append("descripcion")
        if nit_checkout and tercero.identificacion != nit_checkout:
            if (
                not Tercero.objects.filter(identificacion=nit_checkout)
                .exclude(pk=tercero.pk)
                .exists()
            ):
                tercero.identificacion = nit_checkout
                update_fields.append("identificacion")

        if update_fields:
            tercero.save(update_fields=update_fields)
            if trace:
                trace.step(
                    "Tercero actualizado desde checkout",
                    tercero_id=tercero.id,
                    campos=update_fields,
                )

    @classmethod
    def _fecha_pedido(cls, payload: Dict[str, Any]) -> date:
        for key in ("date_created", "date_created_gmt"):
            raw = payload.get(key)
            if not raw:
                continue
            texto = str(raw).replace("Z", "+00:00")
            dt = parse_datetime(texto)
            if dt:
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt, timezone.get_current_timezone())
                return timezone.localdate(dt)
        return timezone.localdate()

    @classmethod
    def _observaciones(cls, payload: Dict[str, Any], order_id: Any) -> str:
        numero = payload.get("number") or order_id
        partes = [f"Pedido WooCommerce #{numero}"]
        nota = (payload.get("customer_note") or "").strip()
        if nota:
            partes.append(nota)
        return " — ".join(partes)[:500]

    @classmethod
    def _respuesta_documento(
        cls,
        documento: Documento,
        *,
        order_id: Any,
        items_count: int,
        idempotent: bool,
    ) -> Dict[str, Any]:
        return {
            "documento_id": documento.id,
            "prefijo": documento.prefijo,
            "numero_documento": documento.numero_documento,
            "documento_externo": documento.documento_externo,
            "order_id": order_id,
            "items_count": items_count,
            "idempotent": idempotent,
        }
