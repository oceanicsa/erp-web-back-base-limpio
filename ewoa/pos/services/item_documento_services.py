"""
Servicio POS para adicionar productos (líneas) al documento desde mesa.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.db.models import Q

from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.core.tenant_transaction import atomic_tenant, resolve_tenant_db_alias
from ewoa.inventory.errors.errores_documento import (
    DocumentoCreateError,
    DocumentoInvalidDataError,
)
from ewoa.inventory.errors.errores_documento_item import (
    DocumentoItemPermissionError,
    DocumentoItemRequiredFieldError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoAuditoria,
    DocumentoItem,
    EstadoEdicionChoices,
    OrigenChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqTipoDocumentoChoices,
    TipoDocumento,
)
from ewoa.inventory.serializers.documentos import (
    DocumentoItemReadSerializer,
    DocumentoItemSerializer,
    DocumentoReadSerializer,
    DocumentoSerializer,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaDatoInvalidoError,
    PosSeccionMesaInactivaError,
    PosSeccionMesaNotFoundError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionMesa
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.kds import PosKdsItemInfo
from ewoa.pos.services.grupos_productos_services import GruposProductosService
from ewoa.pos.utils.coercion import coerce_bool_param, is_blank
from ewoa.pos.utils.fecha_operativa import obtener_fecha_operativa_pos


class PosItemDocumentoService:
    _MESA_MARKER_PREFIX = "[POS_MESA:"
    _MESA_MARKER_RE = re.compile(r"\[POS_MESA:\d+\]")
    _OFFLINE_ORDER_MARKER_PREFIX = "[POS_OFFLINE_ORDER:"
    _FQR_TOKEN_MARKER_PREFIX = "[FQR_TOKEN:"
    _FQR_TOKEN_MARKER_RE = re.compile(r"\[FQR_TOKEN:[^\]]+\]")

    @staticmethod
    def _is_blank(value: Any) -> bool:
        return is_blank(value)

    @staticmethod
    def validate_permissions(user, action: str) -> None:
        if not user.is_authenticated:
            raise DocumentoItemPermissionError()

        permission_map = {
            "create": "inventory.add_documentoitem",
            "read": "inventory.view_producto",
            "update": "inventory.change_documentoitem",
            "delete": "inventory.delete_documentoitem",
        }
        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise DocumentoItemPermissionError()

    @staticmethod
    def _parse_int(value: Any, campo: str) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise PosSeccionMesaDatoInvalidoError(campo=campo) from exc
        if parsed <= 0:
            raise PosSeccionMesaDatoInvalidoError(campo=campo)
        return parsed

    @staticmethod
    def _parse_optional_int(value: Any) -> int | None:
        if PosItemDocumentoService._is_blank(value):
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    @staticmethod
    def _build_mesa_marker(mesa_id: int) -> str:
        return f"{PosItemDocumentoService._MESA_MARKER_PREFIX}{mesa_id}]"

    @staticmethod
    def sync_mesa_marker_in_observaciones(
        observaciones: str | None, mesa_id: int
    ) -> str:
        """Deja un único marcador [POS_MESA:{mesa_id}] coherente con el FK mesa.

        Al mover mesa hay que actualizar este texto; si queda el id anterior,
        `_find_open_documento_for_mesa` (legacy) o reportes pueden reenganchar el
        documento a la mesa origen.
        """
        marker = PosItemDocumentoService._build_mesa_marker(mesa_id)
        obs = (observaciones or "").strip()
        if not obs:
            return marker
        if PosItemDocumentoService._MESA_MARKER_RE.search(obs):
            return PosItemDocumentoService._MESA_MARKER_RE.sub(
                marker, obs, count=1
            ).strip()
        return f"{marker} {obs}".strip()

    @staticmethod
    def _parse_offline_order_key(value: Any) -> str | None:
        if PosItemDocumentoService._is_blank(value):
            return None
        key = str(value).strip()
        if not key:
            return None
        if len(key) > 120:
            raise DocumentoInvalidDataError(
                mensaje="La clave del pedido offline es inválida.",
                solucion=(
                    "Reintente la sincronización desde el POS para generar "
                    "un identificador válido."
                ),
                error_code="POS_OFFLINE_ORDER_INVALID",
            )
        if not re.fullmatch(r"[A-Za-z0-9:_-]+", key):
            raise DocumentoInvalidDataError(
                mensaje="La clave del pedido offline es inválida.",
                solucion=(
                    "Reintente la sincronización desde el POS para generar "
                    "un identificador válido."
                ),
                error_code="POS_OFFLINE_ORDER_INVALID",
            )
        return key

    @staticmethod
    def _build_offline_order_marker(offline_order_key: str) -> str:
        prefix = PosItemDocumentoService._OFFLINE_ORDER_MARKER_PREFIX
        return f"{prefix}{offline_order_key}]"

    @staticmethod
    def _extract_offline_order_key(observaciones: str | None) -> str | None:
        if not observaciones:
            return None
        match = re.search(r"\[POS_OFFLINE_ORDER:([^\]]+)\]", observaciones)
        if not match:
            return None
        raw = (match.group(1) or "").strip()
        return raw or None

    @staticmethod
    def _q_documento_abierto_fecha_operativa(fecha_dia: date) -> Q:
        return Q(fecha_cierre=fecha_dia) | Q(fecha_cierre__isnull=True, fecha=fecha_dia)

    @staticmethod
    def _find_open_documento_for_mesa(user, mesa_id: int) -> Documento | None:
        """Documento abierto de la mesa: solo por FK `mesa` (fuente de verdad).

        El marcador [POS_MESA:N] en observaciones es metadato; no debe usarse en el
        lookup (tras mover mesa el texto puede quedar desfasado y el OR reengancha el
        pedido a la mesa origen).
        """
        fecha_dia = obtener_fecha_operativa_pos(user=user)
        filtro_fecha = PosItemDocumentoService._q_documento_abierto_fecha_operativa(
            fecha_dia
        )
        return (
            Documento.objects.filter(
                filtro_fecha,
                estado_edicion=EstadoEdicionChoices.EN_EDICION,
                anulado=False,
                mesa_id=mesa_id,
            )
            .order_by("-id")
            .first()
        )

    @staticmethod
    def _parse_decimal_campo(value: Any, campo: str) -> Decimal:
        if PosItemDocumentoService._is_blank(value):
            return Decimal("0")
        try:
            parsed = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise DocumentoItemRequiredFieldError(campo=campo) from exc
        return parsed

    @staticmethod
    def _extraer_descuentos_desde_data(data: dict) -> tuple[Decimal, Decimal]:
        return (
            PosItemDocumentoService._parse_decimal_campo(
                data.get("porcentaje_descuento"), "porcentaje_descuento"
            ),
            PosItemDocumentoService._parse_decimal_campo(
                data.get("descuento_valor"), "descuento_valor"
            ),
        )

    @staticmethod
    def _validar_descuentos_pos(
        tipo_doc: TipoDocumento,
        *,
        descuento_porcentaje: Decimal,
        descuento_valor: Decimal,
        cantidad: Any,
        precio_unitario: Any,
    ) -> None:
        if descuento_porcentaje < 0:
            raise DocumentoInvalidDataError(
                mensaje="El descuento porcentaje debe ser mayor o igual a cero.",
                solucion="Ingrese un porcentaje válido entre 0 y 100.",
                campo="porcentaje_descuento",
                error_code="POS_DSCTO_001",
            )
        if descuento_valor < 0:
            raise DocumentoInvalidDataError(
                mensaje="El descuento valor debe ser mayor o igual a cero.",
                solucion="Ingrese un valor de descuento válido.",
                campo="descuento_valor",
                error_code="POS_DSCTO_001",
            )
        if descuento_porcentaje > Decimal("100"):
            raise DocumentoInvalidDataError(
                mensaje="El descuento porcentaje no puede ser mayor a 100.",
                solucion="Ingrese un porcentaje entre 0 y 100.",
                campo="porcentaje_descuento",
                error_code="POS_DSCTO_001",
            )
        if descuento_porcentaje > 0 and descuento_valor > 0:
            raise DocumentoInvalidDataError(
                mensaje=(
                    "No puede aplicar descuento por porcentaje y por valor "
                    "al mismo tiempo."
                ),
                solucion="Use solo uno de los dos tipos de descuento en la línea.",
                campo="descuento",
                error_code="POS_DSCTO_002",
            )

        cantidad_dec = PosItemDocumentoService._parse_decimal_campo(
            cantidad, "cantidad"
        )
        precio_dec = PosItemDocumentoService._parse_decimal_campo(
            precio_unitario, "precio"
        )
        subtotal = cantidad_dec * precio_dec
        if descuento_valor > subtotal:
            raise DocumentoInvalidDataError(
                mensaje="El descuento valor no puede ser mayor al subtotal del ítem.",
                solucion="Reduzca el descuento o aumente cantidad/precio.",
                campo="descuento_valor",
                error_code="POS_DSCTO_003",
            )

        if (
            descuento_porcentaje > 0
            and tipo_doc.det_req_descuento_porcentaje == CabReqTipoDocumentoChoices.NO
        ):
            raise DocumentoInvalidDataError(
                mensaje="Este tipo de documento no permite descuento por porcentaje.",
                solucion="Use descuento por valor o configure el tipo de documento.",
                campo="porcentaje_descuento",
                error_code="POS_DSCTO_004",
            )
        if (
            descuento_valor > 0
            and tipo_doc.det_req_descuento_dinero == CabReqTipoDocumentoChoices.NO
        ):
            raise DocumentoInvalidDataError(
                mensaje="Este tipo de documento no permite descuento por valor.",
                solucion=(
                    "Use descuento por porcentaje o configure el tipo de documento."
                ),
                campo="descuento_valor",
                error_code="POS_DSCTO_004",
            )

    @staticmethod
    def _build_item_payload(  # pylint: disable=too-many-arguments
        documento_id: int,
        bodega_id: int,
        producto_id: int,
        cantidad: Any,
        precio: Any,
        observacion: Any = None,
        *,
        descuento_porcentaje: Decimal | None = None,
        descuento_valor: Decimal | None = None,
    ) -> dict:
        data = {
            "documento": documento_id,
            "bodega": bodega_id,
            "producto": producto_id,
            "cantidad": cantidad,
            "precio_unitario": precio,
        }
        if observacion is not None and observacion != "":
            data["observaciones"] = observacion
        if descuento_porcentaje is not None and descuento_porcentaje > 0:
            data["descuento_porcentaje"] = descuento_porcentaje
        if descuento_valor is not None and descuento_valor > 0:
            data["descuento_valor"] = descuento_valor
        return data

    @staticmethod
    def _build_documento_with_items_response(
        documento: Documento, *, mensaje: str
    ) -> dict:
        documento.refresh_from_db()
        items = (
            documento.documentos_items.select_related(
                "bodega",
                "producto",
                "centro_costo",
                "tercero",
                "impuesto_iva",
                "impuesto_inc",
                "bodega_destino",
            )
            .all()
            .order_by("numero_item")
        )
        doc_data = DocumentoReadSerializer(documento).data
        doc_data["items"] = DocumentoItemReadSerializer(items, many=True).data
        return {"message": mensaje, "data": doc_data}

    _UPDATE_ITEM_FIELD_MAP = {
        "cantidad": "cantidad",
        "porcentaje_descuento": "descuento_porcentaje",
        "descuento_valor": "descuento_valor",
        "observacion": "observaciones",
    }

    @staticmethod
    def _add_item_to_existing_documento(user, data: dict) -> dict:
        """
        Agrega un producto al documento ya existente (payload con `documento`, sin
        `mesa`).
        """
        for field in ["producto", "cantidad", "precio"]:
            if PosItemDocumentoService._is_blank(data.get(field)):
                raise DocumentoItemRequiredFieldError(campo=field)

        documento_raw = data.get("documento")
        documento_id = PosItemDocumentoService._parse_int(documento_raw, "documento")
        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Documento.DoesNotExist as exc:
            raise DocumentoInvalidDataError(
                mensaje="El documento no existe.",
                solucion="Verifique el documento indicado.",
                error_code="DOCINV_006",
            ) from exc

        if documento.es_pagado():
            raise DocumentoInvalidDataError(
                mensaje="Documento pagado.",
                solucion="No se pueden adicionar productos a un documento pagado.",
                error_code="DOCINV_012",
            )

        bodega = Bodega.objects.filter(prefijo=documento.prefijo, activo=True).first()
        if not bodega:
            raise DocumentoCreateError(
                mensaje="No se pudo determinar la bodega para el documento.",
                solucion=(
                    "Verifique la bodega activa asociada al prefijo del documento."
                ),
            )

        descuento_porcentaje, descuento_valor = (
            PosItemDocumentoService._extraer_descuentos_desde_data(data)
        )
        PosItemDocumentoService._validar_descuentos_pos(
            documento.tipo_de_documento,
            descuento_porcentaje=descuento_porcentaje,
            descuento_valor=descuento_valor,
            cantidad=data.get("cantidad"),
            precio_unitario=data.get("precio"),
        )
        item_payload = PosItemDocumentoService._build_item_payload(
            documento_id=documento_id,
            bodega_id=bodega.id,
            producto_id=PosItemDocumentoService._parse_int(
                data.get("producto"), "producto"
            ),
            cantidad=data.get("cantidad"),
            precio=data.get("precio"),
            observacion=data.get("observacion"),
            descuento_porcentaje=descuento_porcentaje,
            descuento_valor=descuento_valor,
        )
        item_serializer = DocumentoItemSerializer(data=item_payload)
        DocumentoItemService.crear_item(user, item_serializer)
        documento = Documento.objects.get(id=item_payload["documento"])
        return PosItemDocumentoService._build_documento_with_items_response(
            documento,
            mensaje="Producto adicionado al documento correctamente",
        )

    @staticmethod
    def _resolve_mesa_y_bodega_para_nuevo_documento(
        user,
        data: dict,
    ) -> tuple[PosSeccionMesa, Bodega, int]:
        """
        Valida mesa y devuelve mesa, bodega y mesa_id.
        """
        required_fields = ["mesa", "tipo_documento", "producto", "cantidad", "precio"]
        for field in required_fields:
            if PosItemDocumentoService._is_blank(data.get(field)):
                raise DocumentoItemRequiredFieldError(campo=field)

        mesa_id = PosItemDocumentoService._parse_int(data.get("mesa"), "mesa")
        mesa = (
            PosSeccionMesa.objects.select_related("seccion_bodega__bodega")
            .filter(id=mesa_id)
            .first()
        )
        if not mesa:
            raise PosSeccionMesaNotFoundError()
        if not mesa.activo:
            raise PosSeccionMesaInactivaError()

        bodega = mesa.seccion_bodega.bodega
        if not bodega or not bodega.prefijo:
            raise DocumentoCreateError(
                mensaje=(
                    "No se pudo resolver el prefijo de bodega para crear el documento."
                ),
                solucion="Configure el prefijo de la bodega asociada a la mesa.",
            )
        return mesa, bodega, mesa_id

    @staticmethod
    def _create_documento_cabecera_desde_mesa(
        user,
        data: dict,
        *,
        mesa: PosSeccionMesa,
        bodega: Bodega,
        mesa_id: int,
        fecha_operativa: date,
        fecha_cierre: date,
    ) -> int:
        """
        Crea la cabecera del documento POS vinculado a la mesa; retorna el id del
        documento.
        """
        # pylint: disable=too-many-arguments,too-many-locals
        marker = PosItemDocumentoService._build_mesa_marker(mesa_id)
        observaciones_doc = (data.get("observacion_documento") or "").strip()
        offline_order_key = PosItemDocumentoService._parse_offline_order_key(
            data.get("offline_order_key")
        )
        if observaciones_doc:
            observaciones_doc = f"{marker} {observaciones_doc}"
        else:
            observaciones_doc = marker
        if offline_order_key:
            offline_marker = PosItemDocumentoService._build_offline_order_marker(
                offline_order_key
            )
            observaciones_doc = f"{observaciones_doc} {offline_marker}".strip()

        tipo_id = PosItemDocumentoService._parse_int(
            data.get("tipo_documento"), "tipo_documento"
        )
        try:
            tipo_doc = TipoDocumento.objects.only("es_documento_electronico").get(
                pk=tipo_id
            )
        except TipoDocumento.DoesNotExist as exc:
            raise DocumentoCreateError(
                mensaje="El tipo de documento no existe.",
                solucion="Verifique el tipo de documento indicado.",
            ) from exc

        documento_payload = {
            "tipo_de_documento": tipo_id,
            "prefijo": bodega.prefijo,
            "fecha": fecha_operativa.isoformat(),
            "fecha_cierre": fecha_cierre.isoformat(),
            "observaciones": observaciones_doc,
            "mesa": mesa.id,
            "vendedor": PosItemDocumentoService._parse_optional_int(
                data.get("vendedor")
            ),
            "tercero": PosItemDocumentoService._parse_optional_int(data.get("tercero")),
            "domicilio_activo": bool(data.get("domicilio_activo", False)),
            "domicilio_monto": data.get("domicilio_monto") or 0,
        }
        if tipo_doc.es_documento_electronico:
            info_electronica = data.get("info_electronica")
            if not isinstance(info_electronica, dict) or len(info_electronica) == 0:
                raise DocumentoInvalidDataError(
                    mensaje=(
                        "Este tipo de documento es electrónico y requiere datos "
                        "en info_electronica."
                    ),
                    solucion=(
                        "Envíe el objeto info_electronica en el cuerpo de la "
                        "petición (mismo formato que en creación de documento "
                        "desde inventario)."
                    ),
                    error_code="DOCINV_006",
                )
            documento_payload["info_electronica"] = info_electronica
        documento_serializer = DocumentoSerializer(data=documento_payload)
        documento_result = DocumentoService.crear_documento(
            user, documento_serializer, contexto_pos=True
        )
        documento_id = documento_result.get("data", {}).get("id")
        return PosItemDocumentoService._parse_int(documento_id, "documento")

    @staticmethod
    def _offline_mesa_conflict_error(
        mesa_id: int, open_doc: Documento
    ) -> DocumentoInvalidDataError:
        return DocumentoInvalidDataError(
            detail={
                "message": "La mesa ya fue ocupada por otro pedido sincronizado.",
                "mesa_id": mesa_id,
                "server_documento_id": open_doc.id,
                "errors": [
                    {
                        "code": "POS_OFFLINE_MESA_CONFLICT",
                        "message": (
                            "La mesa ya fue ocupada por otro pedido sincronizado."
                        ),
                        "solution": (
                            "Seleccione otra mesa para continuar con este pedido "
                            "offline y vuelva a sincronizar."
                        ),
                        "field": "mesa",
                    }
                ],
            }
        )

    @staticmethod
    def _route_open_documento_for_mesa(
        user,
        data: dict,
        *,
        open_doc: Documento,
        mesa_id: int,
    ) -> dict | None:
        compartir_mesa = coerce_bool_param(data.get("compartir_mesa"))
        if compartir_mesa:
            return None

        offline_order_key = PosItemDocumentoService._parse_offline_order_key(
            data.get("offline_order_key")
        )
        if offline_order_key:
            existing_key = PosItemDocumentoService._extract_offline_order_key(
                open_doc.observaciones
            )
            if existing_key == offline_order_key:
                return PosItemDocumentoService._build_documento_with_items_response(
                    open_doc,
                    mensaje="Documento offline recuperado correctamente",
                )
            raise PosItemDocumentoService._offline_mesa_conflict_error(
                mesa_id, open_doc
            )

        data_with_doc = {**data, "documento": open_doc.id}
        data_with_doc.pop("mesa", None)
        return PosItemDocumentoService._add_item_to_existing_documento(
            user, data_with_doc
        )

    @staticmethod
    def _create_documento_and_first_item_from_mesa(user, data: dict) -> dict:
        """
        Primer producto en mesa: crea documento + primera línea.
        """
        # pylint: disable=too-many-locals
        mesa, bodega, mesa_id = (
            PosItemDocumentoService._resolve_mesa_y_bodega_para_nuevo_documento(
                user, data
            )
        )
        fecha_operativa = obtener_fecha_operativa_pos(user=user)
        if not periodo_esta_abierto(fecha_operativa.year, fecha_operativa.month):
            raise DocumentoInvalidDataError(
                mensaje="No hay día aperturado.",
                solucion="Debe aperturar día antes de registrar productos.",
                error_code="CONDIA_007",
            )
        control_abierto = (
            PosControlDiario.objects.filter(
                bodega_id=bodega.id,
                esta_aperturado=True,
            )
            .order_by("-fecha")
            .first()
        )
        if not control_abierto:
            raise DocumentoInvalidDataError(
                mensaje="No hay día aperturado.",
                solucion="Debe aperturar día antes de registrar ítems.",
                error_code="CONDIA_007",
            )

        with transaction.atomic(using=resolve_tenant_db_alias(user)):
            PosSeccionMesa.objects.select_for_update().filter(id=mesa_id).first()
            open_doc = PosItemDocumentoService._find_open_documento_for_mesa(
                user, mesa_id
            )
            if open_doc:
                routed = PosItemDocumentoService._route_open_documento_for_mesa(
                    user,
                    data,
                    open_doc=open_doc,
                    mesa_id=mesa_id,
                )
                if routed is not None:
                    return routed

            documento_id = (
                PosItemDocumentoService._create_documento_cabecera_desde_mesa(
                    user,
                    data,
                    mesa=mesa,
                    bodega=bodega,
                    mesa_id=mesa_id,
                    fecha_operativa=fecha_operativa,
                    fecha_cierre=control_abierto.fecha,
                )
            )
            tipo_id = PosItemDocumentoService._parse_int(
                data.get("tipo_documento"), "tipo_documento"
            )
            tipo_doc = TipoDocumento.objects.get(pk=tipo_id)
            descuento_porcentaje, descuento_valor = (
                PosItemDocumentoService._extraer_descuentos_desde_data(data)
            )
            PosItemDocumentoService._validar_descuentos_pos(
                tipo_doc,
                descuento_porcentaje=descuento_porcentaje,
                descuento_valor=descuento_valor,
                cantidad=data.get("cantidad"),
                precio_unitario=data.get("precio"),
            )
            item_payload = PosItemDocumentoService._build_item_payload(
                documento_id=documento_id,
                bodega_id=bodega.id,
                producto_id=PosItemDocumentoService._parse_int(
                    data.get("producto"), "producto"
                ),
                cantidad=data.get("cantidad"),
                precio=data.get("precio"),
                observacion=data.get("observacion"),
                descuento_porcentaje=descuento_porcentaje,
                descuento_valor=descuento_valor,
            )
            item_serializer = DocumentoItemSerializer(data=item_payload)
            DocumentoItemService.crear_item(user, item_serializer)

        documento = Documento.objects.get(id=documento_id)
        return PosItemDocumentoService._build_documento_with_items_response(
            documento,
            mensaje="Documento creado exitosamente",
        )

    @staticmethod
    def _build_fqr_token_marker(facturacion_qr_token: str) -> str:
        token = (facturacion_qr_token or "").strip()
        return f"{PosItemDocumentoService._FQR_TOKEN_MARKER_PREFIX}{token}]"

    @staticmethod
    def _extract_fqr_token_legacy(observaciones: str | None) -> str:
        if not observaciones:
            return ""
        match = PosItemDocumentoService._FQR_TOKEN_MARKER_RE.search(observaciones)
        if not match:
            return ""
        raw = match.group(0)
        prefix = PosItemDocumentoService._FQR_TOKEN_MARKER_PREFIX
        if not raw.startswith(prefix) or not raw.endswith("]"):
            return ""
        return raw[len(prefix) : -1].strip()

    @staticmethod
    def token_tienda_virtual_documento(documento: Documento) -> str:
        almacenado = (
            getattr(documento, "facturacion_qr_public_token", None) or ""
        ).strip()
        if almacenado:
            return almacenado
        return PosItemDocumentoService._extract_fqr_token_legacy(
            documento.observaciones
        )

    @staticmethod
    def documento_es_tienda_virtual(documento: Documento) -> bool:
        if documento.origen == OrigenChoices.TIENDA_VIRTUAL:
            return True
        if PosItemDocumentoService.token_tienda_virtual_documento(documento):
            return True
        return PosItemDocumentoService._FQR_TOKEN_MARKER_PREFIX in (
            documento.observaciones or ""
        )

    @staticmethod
    def documento_pertenece_token_tienda(
        documento: Documento, facturacion_qr_token: str
    ) -> bool:
        esperado = (facturacion_qr_token or "").strip()
        if not esperado:
            return False
        return (
            PosItemDocumentoService.token_tienda_virtual_documento(documento)
            == esperado
        )

    @classmethod
    def _find_open_documento_facturacion_qr(
        cls, *, facturacion_qr_token: str, fecha: date
    ) -> Documento | None:
        token = (facturacion_qr_token or "").strip()
        if not token:
            return None
        marker = cls._build_fqr_token_marker(token)
        filtro_fecha = cls._q_documento_abierto_fecha_operativa(fecha)
        base = Documento.objects.filter(
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            qr_pagado=False,
            qr_awaiting_payment=False,
        ).filter(filtro_fecha)
        doc = base.filter(facturacion_qr_public_token=token).order_by("-id").first()
        if doc:
            return doc
        return base.filter(observaciones__contains=marker).order_by("-id").first()

    @classmethod
    def _create_documento_cabecera_facturacion_qr(
        cls,
        user,
        data: dict,
        *,
        bodega: Bodega,
        facturacion_qr_token: str,
        fecha_operativa: date,
    ) -> int:
        # pylint: disable=too-many-arguments,too-many-locals
        token_publico = (facturacion_qr_token or "").strip()
        observaciones_doc = (data.get("observacion_documento") or "").strip() or None
        tipo_id = cls._parse_int(data.get("tipo_documento"), "tipo_documento")
        try:
            tipo_doc = TipoDocumento.objects.only("es_documento_electronico").get(
                pk=tipo_id
            )
        except TipoDocumento.DoesNotExist as exc:
            raise DocumentoCreateError(
                mensaje="El tipo de documento no existe.",
                solucion="Verifique el tipo de documento indicado.",
            ) from exc

        documento_payload = {
            "tipo_de_documento": tipo_id,
            "prefijo": bodega.prefijo,
            "fecha": fecha_operativa.isoformat(),
            "fecha_cierre": fecha_operativa.isoformat(),
            "observaciones": observaciones_doc,
            "vendedor": cls._parse_optional_int(data.get("vendedor")),
            "tercero": cls._parse_optional_int(data.get("tercero")),
            "domicilio_activo": bool(data.get("domicilio_activo", False)),
            "domicilio_monto": data.get("domicilio_monto") or 0,
        }
        if data.get("domiciliario"):
            documento_payload["domiciliario"] = cls._parse_optional_int(
                data.get("domiciliario")
            )
        if data.get("despacho_direccion"):
            documento_payload["despacho_direccion"] = data.get("despacho_direccion")
        if data.get("despacho_ciudad"):
            documento_payload["despacho_ciudad"] = data.get("despacho_ciudad")

        if tipo_doc.es_documento_electronico:
            info_electronica = data.get("info_electronica")
            if not isinstance(info_electronica, dict) or len(info_electronica) == 0:
                raise DocumentoInvalidDataError(
                    mensaje=(
                        "Este tipo de documento es electrónico y requiere datos "
                        "en info_electronica."
                    ),
                    solucion=(
                        "Envíe el objeto info_electronica en el cuerpo de la "
                        "petición."
                    ),
                    error_code="DOCINV_006",
                )
            documento_payload["info_electronica"] = info_electronica

        documento_serializer = DocumentoSerializer(data=documento_payload)
        documento_result = DocumentoService.crear_documento(
            user, documento_serializer, contexto_pos=True
        )
        documento_id = documento_result.get("data", {}).get("id")
        doc_id = cls._parse_int(documento_id, "documento")
        Documento.objects.filter(pk=doc_id).update(
            origen=OrigenChoices.TIENDA_VIRTUAL,
            facturacion_qr_public_token=token_publico,
        )
        return doc_id

    @classmethod
    def _create_documento_and_first_item_facturacion_qr(cls, user, data: dict) -> dict:
        # pylint: disable=too-many-locals
        facturacion_qr_token = (data.get("facturacion_qr_token") or "").strip()
        if not facturacion_qr_token:
            raise DocumentoInvalidDataError(
                mensaje="Falta token de sesión tienda virtual.",
                solucion="Inicie sesión desde el enlace o QR de la tienda.",
                error_code="DOCINV_006",
            )
        bodega_id = cls._parse_int(data.get("bodega"), "bodega")
        bodega = Bodega.objects.filter(pk=bodega_id, activo=True).first()
        if not bodega or not bodega.prefijo:
            raise DocumentoInvalidDataError(
                mensaje="Bodega no válida para la venta.",
                solucion="Configure la bodega en la tienda virtual.",
                error_code="DOCINV_006",
            )

        fecha_operativa = date.today()
        if not periodo_esta_abierto(fecha_operativa.year, fecha_operativa.month):
            raise DocumentoInvalidDataError(
                mensaje="Período contable cerrado.",
                solucion="Contacte al comercio.",
                error_code="CONDIA_007",
            )

        db_alias = resolve_tenant_db_alias(user)
        with transaction.atomic(using=db_alias):
            open_doc = cls._find_open_documento_facturacion_qr(
                facturacion_qr_token=facturacion_qr_token,
                fecha=fecha_operativa,
            )
            if open_doc:
                data_with_doc = {**data, "documento": open_doc.id}
                data_with_doc.pop("facturacion_qr_token", None)
                data_with_doc.pop("bodega", None)
                return cls._add_item_to_existing_documento(user, data_with_doc)

            documento_id = cls._create_documento_cabecera_facturacion_qr(
                user,
                data,
                bodega=bodega,
                facturacion_qr_token=facturacion_qr_token,
                fecha_operativa=fecha_operativa,
            )
            tipo_id = cls._parse_int(data.get("tipo_documento"), "tipo_documento")
            tipo_doc = TipoDocumento.objects.get(pk=tipo_id)
            descuento_porcentaje, descuento_valor = cls._extraer_descuentos_desde_data(
                data
            )
            cls._validar_descuentos_pos(
                tipo_doc,
                descuento_porcentaje=descuento_porcentaje,
                descuento_valor=descuento_valor,
                cantidad=data.get("cantidad"),
                precio_unitario=data.get("precio"),
            )
            item_payload = cls._build_item_payload(
                documento_id=documento_id,
                bodega_id=bodega.id,
                producto_id=cls._parse_int(data.get("producto"), "producto"),
                cantidad=data.get("cantidad"),
                precio=data.get("precio"),
                observacion=data.get("observacion"),
                descuento_porcentaje=descuento_porcentaje,
                descuento_valor=descuento_valor,
            )
            item_serializer = DocumentoItemSerializer(data=item_payload)
            DocumentoItemService.crear_item(user, item_serializer)

        documento = Documento.objects.get(id=documento_id)
        return cls._build_documento_with_items_response(
            documento,
            mensaje="Documento creado exitosamente",
        )

    @staticmethod
    @atomic_tenant
    def create_item_documento(user, data: dict) -> dict:
        PosItemDocumentoService.validate_permissions(user, "create")

        if not PosItemDocumentoService._is_blank(data.get("facturacion_qr_token")):
            return (
                PosItemDocumentoService._create_documento_and_first_item_facturacion_qr(
                    user, data
                )
            )

        mesa_raw = data.get("mesa")
        documento_raw = data.get("documento")
        if not PosItemDocumentoService._is_blank(
            documento_raw
        ) and not PosItemDocumentoService._is_blank(mesa_raw):
            raise DocumentoInvalidDataError(
                mensaje=(
                    "Solo se permite indicar la mesa a adicionar o el documento "
                    "en el que registrar el producto."
                ),
                solucion="Envíe únicamente mesa o documento en la solicitud.",
                error_code="DOCINV_006",
            )

        if not PosItemDocumentoService._is_blank(documento_raw):
            return PosItemDocumentoService._add_item_to_existing_documento(user, data)

        # Si la mesa ya tiene un documento abierto, agregar el producto a ese
        # documento en vez de crear uno nuevo (recarga / pérdida de estado).
        if not PosItemDocumentoService._is_blank(mesa_raw):
            mesa_id = PosItemDocumentoService._parse_int(mesa_raw, "mesa")
            open_doc = PosItemDocumentoService._find_open_documento_for_mesa(
                user, mesa_id
            )
            if open_doc:
                routed = PosItemDocumentoService._route_open_documento_for_mesa(
                    user,
                    data,
                    open_doc=open_doc,
                    mesa_id=mesa_id,
                )
                if routed is not None:
                    return routed

        return PosItemDocumentoService._create_documento_and_first_item_from_mesa(
            user, data
        )

    @staticmethod
    def _parse_pos_item_id(item_id: int) -> int:
        try:
            return PosItemDocumentoService._parse_int(item_id, "id")
        except PosSeccionMesaDatoInvalidoError as exc:
            raise DocumentoItemRequiredFieldError(campo="id") from exc

    @staticmethod
    def _get_documento_item_editable_o_error(item_id_int: int) -> DocumentoItem:
        try:
            item = DocumentoItem.objects.select_related(
                "documento", "documento__tipo_de_documento"
            ).get(id=item_id_int)
        except DocumentoItem.DoesNotExist as exc:
            raise DocumentoInvalidDataError(
                mensaje="El producto no existe.",
                solucion="Verifique el id del producto a modificar.",
                error_code="DOCINV_006",
            ) from exc
        if item.documento.es_pagado():
            raise DocumentoInvalidDataError(
                mensaje="Documento pagado.",
                solucion="No se puede modificar un producto de un documento pagado.",
                error_code="DOCINV_012",
            )
        return item

    @staticmethod
    def _incoming_fields_para_update_item(data: dict) -> dict:
        return {
            key: value
            for key, value in data.items()
            if key in PosItemDocumentoService._UPDATE_ITEM_FIELD_MAP
            and value is not None
        }

    @staticmethod
    def _validar_cantidad_update_item(incoming_fields: dict) -> None:
        if "cantidad" not in incoming_fields:
            return
        try:
            if float(incoming_fields["cantidad"]) <= 0:
                raise DocumentoItemRequiredFieldError(campo="cantidad")
        except (TypeError, ValueError) as exc:
            raise DocumentoItemRequiredFieldError(campo="cantidad") from exc

    @staticmethod
    def _snapshot_item_para_auditoria(item: DocumentoItem) -> dict:
        return {
            "cantidad": str(item.cantidad),
            "descuento_porcentaje": str(item.descuento_porcentaje or 0),
            "descuento_valor": str(item.descuento_valor or 0),
            "observaciones": item.observaciones or "",
        }

    @staticmethod
    def _build_item_update_payload(item: DocumentoItem, incoming_fields: dict) -> dict:
        # Base mínima requerida por DocumentoItemService._validar_campos_requeridos
        # y _validar_reglas_venta (precio_unitario)
        update_payload = {
            "documento": item.documento_id,
            "bodega": item.bodega_id,
            "producto": item.producto_id,
            "cantidad": item.cantidad,
            "precio_unitario": item.precio_unitario,
        }
        for source, target in PosItemDocumentoService._UPDATE_ITEM_FIELD_MAP.items():
            if source in incoming_fields:
                update_payload[target] = incoming_fields[source]
        return update_payload

    @staticmethod
    def _auditar_modificacion_item_pos(
        user, item: DocumentoItem, old_data: dict
    ) -> None:
        item.refresh_from_db()
        DocumentoAuditoria.objects.create(
            documento=item.documento,
            documento_item=item,
            usuario=user if getattr(user, "is_authenticated", False) else None,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_ITEM,
            motivo="Modificación de producto POS",
            datos_anteriores=old_data,
            datos_nuevos=PosItemDocumentoService._snapshot_item_para_auditoria(item),
        )

    @staticmethod
    def update_item_documento(user, item_id: int, data: dict) -> dict:
        """Modificar producto POS (PUT /api/pos/item-documento/{id}).

        Campos soportados: cantidad, porcentaje_descuento, descuento_valor, observacion.
        """
        item_id_int = PosItemDocumentoService._parse_pos_item_id(item_id)
        item = PosItemDocumentoService._get_documento_item_editable_o_error(item_id_int)

        incoming_fields = PosItemDocumentoService._incoming_fields_para_update_item(
            data
        )
        if not incoming_fields:
            raise DocumentoItemRequiredFieldError(campo="modificacion")
        PosItemDocumentoService._validar_cantidad_update_item(incoming_fields)

        cantidad_efectiva = incoming_fields.get("cantidad", item.cantidad)
        descuento_pct_efectivo = (
            PosItemDocumentoService._parse_decimal_campo(
                incoming_fields.get("porcentaje_descuento"),
                "porcentaje_descuento",
            )
            if "porcentaje_descuento" in incoming_fields
            else Decimal(str(item.descuento_porcentaje or 0))
        )
        descuento_valor_efectivo = (
            PosItemDocumentoService._parse_decimal_campo(
                incoming_fields.get("descuento_valor"), "descuento_valor"
            )
            if "descuento_valor" in incoming_fields
            else Decimal(str(item.descuento_valor or 0))
        )
        PosItemDocumentoService._validar_descuentos_pos(
            item.documento.tipo_de_documento,
            descuento_porcentaje=descuento_pct_efectivo,
            descuento_valor=descuento_valor_efectivo,
            cantidad=cantidad_efectiva,
            precio_unitario=item.precio_unitario,
        )

        old_data = PosItemDocumentoService._snapshot_item_para_auditoria(item)
        update_payload = PosItemDocumentoService._build_item_update_payload(
            item, incoming_fields
        )
        serializer = DocumentoItemSerializer(
            instance=item, data=update_payload, partial=True
        )
        result = DocumentoItemService.update_item(user, item_id_int, serializer)
        PosItemDocumentoService._auditar_modificacion_item_pos(user, item, old_data)
        if PosKdsItemInfo.objects.filter(documento_item_id=item_id_int).exists():
            from ewoa.pos.services.documento_comanda_services import (
                DocumentoComandaService,
            )

            DocumentoComandaService.notificar_refresco_kds_pedido(
                user, item.documento_id
            )
        return result

    @staticmethod
    def get_grupos_productos(user) -> dict:
        PosItemDocumentoService.validate_permissions(user, "read")
        return {
            "message": "Grupos-Productos",
            "data": GruposProductosService.get_grupos_con_productos(user),
        }

    @staticmethod
    def delete_item_documento(user, item_id: int, motivo: Any = None) -> dict:
        """Eliminar producto POS (DELETE /api/pos/item-documento/{id}).

        Registra historial con motivo antes de eliminar.
        """
        PosItemDocumentoService.validate_permissions(user, "delete")
        item_id_int = PosItemDocumentoService._parse_int(item_id, "id")

        try:
            item = DocumentoItem.objects.select_related(
                "documento",
                "bodega",
                "producto",
                "bodega_destino",
            ).get(id=item_id_int)
        except DocumentoItem.DoesNotExist as exc:
            raise DocumentoInvalidDataError(
                mensaje="El producto no existe.",
                solucion="Verifique el id del producto a eliminar.",
                error_code="DOCINV_006",
            ) from exc

        if item.documento.es_pagado():
            raise DocumentoInvalidDataError(
                mensaje="Documento pagado.",
                solucion="No se puede eliminar un producto de un documento pagado.",
                error_code="DOCINV_012",
            )

        motivo_txt = (
            str(motivo).strip() if motivo is not None else ""
        ) or "(No se registró motivo)"
        obs_item = (item.observaciones or "").strip()
        observaciones_historial = (
            f"{obs_item} | Motivo eliminación: {motivo_txt}"
            if obs_item
            else f"Motivo eliminación: {motivo_txt}"
        )
        old_data = {
            "cantidad": str(item.cantidad),
            "precio_unitario": str(item.precio_unitario or 0),
            "observaciones": item.observaciones or "",
        }
        result = DocumentoItemService.delete_item(
            user,
            item_id_int,
            kds_eliminacion_observaciones=observaciones_historial,
        )
        DocumentoAuditoria.objects.create(
            documento=item.documento,
            documento_item=None,
            usuario=user if getattr(user, "is_authenticated", False) else None,
            accion=DocumentoAuditoria.ACCION_ELIMINAR_ITEM,
            motivo=motivo_txt,
            datos_anteriores=old_data,
            datos_nuevos={},
        )
        return result
