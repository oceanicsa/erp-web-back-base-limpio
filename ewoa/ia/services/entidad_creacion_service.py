"""Creación de maestros/documentos desde OceanicIA reutilizando serializers + services HTTP."""

from __future__ import annotations

import re
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from rest_framework.exceptions import ValidationError

from ewoa.common.models.tercero import Tercero
from ewoa.common.serializers.tercero import TerceroCreateSerializer
from ewoa.common.services.tercero_services import TerceroService
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.errors.mensajes import mensaje_desde_exc
from ewoa.ia.services.factura_creacion_service import IaFacturaCreacionService
from ewoa.ia.services.tarifa_iva_ia_resolver import normalizar_tarifa_iva_en_payload
from ewoa.ia.services.catalogo_fk_ia_resolver import (
    normalizar_aliases_item_factura,
    normalizar_catalogos_documento_en_payload,
    normalizar_catalogos_producto_en_payload,
)
from ewoa.ia.services.tipo_inventario_ia_resolver import (
    normalizar_tipo_inventario_en_payload,
)
from ewoa.ia.services.fk_resolver_service import (
    es_fk_numerica,
    resolver_bodega_fk,
    resolver_producto_fk,
    resolver_tercero_fk,
    resolver_vendedor_fk,
)
from ewoa.ia.services.readonly_query_service import json_safe_value
from ewoa.ia.services.tercero_identificacion_inferencia import (
    extraer_nombre_tercero_de_payload,
    inferir_codigo_dian_identificacion,
    inferir_naturaleza_juridica,
    mensaje_solicitar_identificacion_tercero,
    normalizar_identificacion,
    obtener_tipo_identificacion_por_codigo,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, EstadoPagoChoices
from ewoa.inventory.models.productos import Producto, ProductoPrecio
from ewoa.inventory.serializers.documentos import (
    DocumentoItemSerializer,
    DocumentoSerializer,
)
from ewoa.inventory.serializers.productos import ProductoSerializer
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.producto_services import ProductoService
from ewoa.utils.formatters import formato_colombiano


class IaEntidadCreacionService:
    """
    Nefer envía el mismo JSON que el front HTTP.
    ERP valida con serializers y crea con los services actuales.
    """

    HANDLERS = {
        "crear_tercero": "tercero",
        "crear_producto": "producto",
        "crear_factura_venta": "factura",
        "crear_factura_compra": "factura",
    }

    @classmethod
    def ejecutar(
        cls,
        *,
        user: AbstractUser,
        action_name: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        kind = cls.HANDLERS.get(action_name)
        if not kind:
            raise IaAccionNoEjecutableError(
                motivo=f"acción de creación no soportada: {action_name}"
            )

        confirmado = bool(params.get("confirmado"))
        try:
            if kind == "tercero":
                return cls._flujo_tercero(
                    user=user, params=params, confirmado=confirmado
                )
            if kind == "producto":
                return cls._flujo_producto(
                    user=user, params=params, confirmado=confirmado
                )
            return cls._flujo_factura(
                user=user,
                action_name=action_name,
                params=params,
                confirmado=confirmado,
            )
        except IaAccionNoEjecutableError:
            raise
        except Exception as exc:
            raise IaAccionNoEjecutableError(motivo=mensaje_desde_exc(exc)) from exc

    # ------------------------------------------------------------------
    # Tercero
    # ------------------------------------------------------------------

    @staticmethod
    def _aplicar_nombre_persona(data: dict[str, Any], nombre_completo: str) -> None:
        partes = [p for p in nombre_completo.strip().split() if p]
        if not partes:
            return
        if len(partes) == 1:
            data.setdefault("primerNombre", partes[0])
            return
        data.setdefault("primerNombre", partes[0])
        data.setdefault("apellido", partes[1])
        if len(partes) > 2:
            data.setdefault("segundoApellido", " ".join(partes[2:]))

    @classmethod
    def _inferir_doc_type_tercero(cls, payload: dict[str, Any]) -> None:
        identificacion = str(payload.get("nit") or payload.get("identificacion") or "")
        if not identificacion.strip():
            return
        codigo_dian = inferir_codigo_dian_identificacion(identificacion)
        tipo = obtener_tipo_identificacion_por_codigo(codigo_dian)
        if tipo is None:
            etiqueta = "NIT" if codigo_dian == "31" else "cédula"
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"Para crear el tercero, necesitamos el tipo de identificación "
                    f"«{etiqueta}» activo en la empresa. "
                    f"¿Deseas que te ayude a configurarlo?"
                )
            )
        payload["docType"] = tipo.id
        payload["naturalezaJuridica"] = inferir_naturaleza_juridica(codigo_dian)
        nit_norm = normalizar_identificacion(identificacion)
        if nit_norm and not payload.get("nit"):
            payload["nit"] = nit_norm

    @classmethod
    def _enriquecer_payload_tercero(cls, payload: dict[str, Any]) -> dict[str, Any]:
        """Normaliza NIT, infiere docType/naturaleza y aplica defaults mínimos."""
        data = deepcopy(payload)
        nit = str(data.get("nit") or data.get("identificacion") or "").strip()
        if nit and not data.get("nit"):
            data["nit"] = nit

        nombre_completo = (
            data.get("descripcion")
            or data.get("nombre")
            or data.get("nombreCompleto")
            or data.get("nombre_completo")
        )
        if nombre_completo and not data.get("primerNombre"):
            cls._aplicar_nombre_persona(data, str(nombre_completo))
            if data.get("descripcion") == nombre_completo:
                data.pop("descripcion", None)

        cls._inferir_doc_type_tercero(data)

        data.setdefault("activo", True)
        if "esCliente" not in data and "es_cliente" not in data:
            data.setdefault("esCliente", True)
        if "esProveedor" not in data and "es_proveedor" not in data:
            data.setdefault("esProveedor", True)
        return data

    @classmethod
    def _assert_doc_type_tercero(cls, payload: dict[str, Any]) -> None:
        if payload.get("docType") not in (None, ""):
            return
        nombre = extraer_nombre_tercero_de_payload(payload)
        raise IaAccionNoEjecutableError(
            motivo=mensaje_solicitar_identificacion_tercero(nombre)
        )

    @staticmethod
    def _tercero_activo_por_identificacion(identificacion: str) -> Tercero | None:
        if not identificacion:
            return None
        return Tercero.objects.filter(
            identificacion=identificacion, activo=True
        ).first()

    @classmethod
    def _payload_tercero(cls, params: dict[str, Any]) -> dict[str, Any]:
        payload = params.get("payload")
        if isinstance(payload, dict) and payload:
            return deepcopy(payload)
        # Compat: params planos = body HTTP
        data = {
            k: v
            for k, v in params.items()
            if k not in ("confirmado", "payload") and v not in (None, "", [], {})
        }
        if not data:
            raise IaAccionNoEjecutableError(
                motivo=(
                    "falta el payload del tercero (mismo JSON que POST /api/terceros/)"
                )
            )
        return deepcopy(data)

    @classmethod
    def _validar_tercero(cls, payload: dict[str, Any]) -> TerceroCreateSerializer:
        serializer = TerceroCreateSerializer(data=payload)
        if not serializer.is_valid():
            raise ValidationError(serializer.errors)
        return serializer

    @classmethod
    def _flujo_tercero(
        cls,
        *,
        user: AbstractUser,
        params: dict[str, Any],
        confirmado: bool,
    ) -> dict[str, Any]:
        payload = cls._enriquecer_payload_tercero(cls._payload_tercero(params))
        cls._assert_doc_type_tercero(payload)
        existente = cls._tercero_activo_por_identificacion(
            str(payload.get("nit") or "")
        )
        if existente:
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"Ya tenemos un tercero activo con identificación "
                    f"{payload.get('nit')} ({existente.nombre_completo}). "
                    f"Podemos usar ese registro o indicar otra identificación."
                )
            )
        serializer = cls._validar_tercero(payload)
        resumen = {
            "entidad": "tercero",
            "identificacion": payload.get("nit") or payload.get("identificacion"),
            "nombre": (
                payload.get("descripcion")
                or " ".join(
                    p
                    for p in (
                        payload.get("primerNombre"),
                        payload.get("apellido"),
                    )
                    if p
                ).strip()
                or payload.get("nit")
            ),
            "es_cliente": bool(payload.get("esCliente", payload.get("es_cliente"))),
            "es_proveedor": bool(
                payload.get("esProveedor", payload.get("es_proveedor"))
            ),
            "payload": payload,
        }
        accion_propuesta = {
            "action_name": "crear_tercero",
            "params": {"payload": payload},
        }
        if not confirmado:
            return {
                "status": "pending_confirmation",
                "message": (
                    f"Propongo crear el tercero "
                    f"{resumen['nombre']} ({resumen['identificacion']}). "
                    "¿Confirmas?"
                ),
                "resumen": resumen,
                "accion_propuesta": accion_propuesta,
            }

        # Re-instanciar: create_tercero consume initial_data / is_valid interno
        result = TerceroService.create_tercero(
            user, TerceroCreateSerializer(data=payload)
        )
        data = result.get("data") if isinstance(result, dict) else None
        tercero_id = None
        if isinstance(data, dict):
            tercero_id = data.get("id")
        return {
            "status": "created",
            "message": (
                result.get("message")
                if isinstance(result, dict)
                else "Tercero creado correctamente."
            ),
            "entidad": "tercero",
            "entidad_id": tercero_id,
            "data": data,
            "resumen": {**resumen, "id": tercero_id},
        }

    # ------------------------------------------------------------------
    # Producto
    # ------------------------------------------------------------------

    @staticmethod
    def _preparar_datos_producto(data: dict[str, Any]) -> dict[str, Any]:
        """Aplica los mismos defaults que ProductoService.create_producto (parametrización tenant)."""
        ProductoService._normalizar_fks_vacias(data)
        ProductoService._asignar_unidad_medida_por_defecto_si_vacia(data)
        ProductoService._asignar_tarifa_iva_por_defecto_si_vacia(data)
        ProductoService._asignar_tarifa_inc_por_defecto_si_vacia(data)
        ProductoService._asignar_maneja_existencias_por_defecto_si_vacia(data)
        if data.get("usar_en_facturacion") in (None, ""):
            data["usar_en_facturacion"] = True
        if data.get("activo") in (None, ""):
            data["activo"] = True
        return data

    @classmethod
    def _payload_producto(cls, params: dict[str, Any]) -> dict[str, Any]:
        payload = params.get("payload")
        if isinstance(payload, dict) and payload:
            return deepcopy(payload)
        data = {
            k: v
            for k, v in params.items()
            if k not in ("confirmado", "payload") and v not in (None, "", [], {})
        }
        if not data:
            raise IaAccionNoEjecutableError(
                motivo=(
                    "falta el payload del producto (mismo JSON que POST /api/productos/)"
                )
            )
        return deepcopy(data)

    @classmethod
    def _flujo_producto(
        cls,
        *,
        user: AbstractUser,
        params: dict[str, Any],
        confirmado: bool,
    ) -> dict[str, Any]:
        raw = cls._payload_producto(params)
        normalizar_tarifa_iva_en_payload(raw)
        normalizar_tipo_inventario_en_payload(raw)
        normalizar_catalogos_producto_en_payload(raw)
        cls._exigir_tarifa_iva_producto(raw)
        data, precios_data, etiquetas_data, codigos_barra_data = (
            ProductoService.extract_request_data(raw)
        )
        preview = cls._preparar_datos_producto(deepcopy(data))
        preview_ser = ProductoSerializer(data=preview)
        if not preview_ser.is_valid():
            # Si fallan FKs de default placeholder, exigir campos reales
            raise ValidationError(preview_ser.errors)

        tarifa_iva_txt = cls._etiqueta_tarifa_iva(preview.get("tarifa_iva"))
        resumen = {
            "entidad": "producto",
            "codigo": preview.get("codigo") or "(automático)",
            "descripcion": preview.get("descripcion"),
            "tarifa_iva": tarifa_iva_txt,
            "activo": preview.get("activo", True),
            "precios": precios_data or [],
            "payload": raw,
        }
        accion_propuesta = {
            "action_name": "crear_producto",
            "params": {"payload": raw},
        }
        if not confirmado:
            return {
                "status": "pending_confirmation",
                "message": (
                    f"Propongo crear el producto "
                    f"'{resumen['descripcion']}' "
                    f"(código {resumen['codigo']}, IVA {tarifa_iva_txt}). ¿Confirmas?"
                ),
                "resumen": resumen,
                "accion_propuesta": accion_propuesta,
            }

        result = ProductoService.create_producto(
            user,
            ProductoSerializer(data=data),
            precios_data,
            etiquetas_data,
            codigos_barra_data,
        )
        pdata = result.get("data") if isinstance(result, dict) else None
        producto_id = pdata.get("id") if isinstance(pdata, dict) else None
        return {
            "status": "created",
            "message": (
                result.get("message")
                if isinstance(result, dict)
                else "Producto creado correctamente."
            ),
            "entidad": "producto",
            "entidad_id": producto_id,
            "data": pdata,
            "resumen": {**resumen, "id": producto_id},
        }

    # ------------------------------------------------------------------
    # Factura (documento + items HTTP, o fallback soft-resolve legacy)
    # ------------------------------------------------------------------

    @classmethod
    def _flujo_factura(
        cls,
        *,
        user: AbstractUser,
        action_name: str,
        params: dict[str, Any],
        confirmado: bool,
    ) -> dict[str, Any]:
        documento = params.get("documento")
        items = params.get("items")
        # Contrato preferido: body HTTP de documento + lista de items
        if isinstance(documento, dict) and documento:
            return cls._flujo_factura_http(
                user=user,
                action_name=action_name,
                documento=deepcopy(documento),
                items=deepcopy(items) if isinstance(items, list) else [],
                confirmado=confirmado,
                params=params,
            )

        # Fallback: resolución por nombre/código (contrato v1)
        legacy = dict(params)
        legacy["confirmado"] = confirmado
        return IaFacturaCreacionService.ejecutar(
            user=user,
            action_name=action_name,
            params=legacy,
        )

    @staticmethod
    def _exigir_tarifa_iva_producto(raw: dict[str, Any]) -> None:
        if raw.get("tarifa_iva") not in (None, ""):
            return
        raise IaAccionNoEjecutableError(
            motivo=(
                "Indícame la tarifa de IVA del producto "
                "(por ejemplo 19 % o 5 %) y lo busco en el catálogo."
            )
        )

    @staticmethod
    def _etiqueta_tarifa_iva(tarifa_iva_id: Any) -> str:
        if tarifa_iva_id in (None, ""):
            return "(sin IVA)"
        try:
            from ewoa.inventory.models.tasa_impuestos import DianTarifaIva

            tarifa = DianTarifaIva.objects.filter(
                pk=int(tarifa_iva_id), activo=True
            ).first()
            if tarifa:
                pct = getattr(tarifa, "porcentaje", None)
                desc = getattr(tarifa, "descripcion", "") or ""
                if pct is not None:
                    if desc:
                        return f"{pct:g} % ({desc})"
                    return f"{pct:g} %"
                return desc or str(tarifa_iva_id)
        except (TypeError, ValueError, RuntimeError):
            pass
        return str(tarifa_iva_id)

    @staticmethod
    def _inyectar_tercero_en_documento(
        documento: dict[str, Any], params: dict[str, Any]
    ) -> None:
        """Acepta tercero en documento.tercero o en params raíz (contrato Nefer legacy)."""
        if documento.get("tercero") not in (None, ""):
            return
        for key in ("tercero_id", "tercero_identificacion", "tercero_nombre"):
            valor = params.get(key)
            if valor not in (None, ""):
                documento["tercero"] = valor
                return

    @staticmethod
    def _inyectar_vendedor_en_documento(
        documento: dict[str, Any], params: dict[str, Any]
    ) -> None:
        if documento.get("vendedor") not in (None, ""):
            return
        for key in ("vendedor_id", "vendedor_identificacion", "vendedor_nombre"):
            valor = params.get(key)
            if valor not in (None, ""):
                documento["vendedor"] = valor
                return

    _CABECERA_REQ_CAMPOS: tuple[tuple[str, str, str], ...] = (
        ("cab_req_vendedor", "vendedor", "el vendedor"),
        ("cab_req_tercero", "tercero", "el tercero"),
        ("cab_req_forma_pago", "forma_de_pago", "la forma de pago"),
        ("cab_req_documento_externo", "documento_externo", "el documento externo"),
        ("cab_req_observacion", "observaciones", "la observación"),
        ("cab_req_dir_despacho", "direccion_despacho", "la dirección de despacho"),
        ("cab_req_patron_contable", "patron_contable", "el patrón contable"),
        ("cab_req_orden_de_compra", "orden_de_compra", "la orden de compra"),
        ("cab_req_contrato", "contrato", "el contrato"),
        (
            "cab_req_operador_crediticio",
            "operador_crediticio",
            "el operador crediticio",
        ),
        ("cab_req_flete", "flete", "el flete"),
        ("cab_req_domicilio", "domicilio", "el domicilio"),
        ("cab_req_propina", "propina", "la propina"),
        ("cab_req_inc_bolsa", "inc_bolsa", "el INC de bolsa"),
    )

    @classmethod
    def _aplicar_defaults_cabecera(
        cls,
        *,
        user: AbstractUser,
        documento: dict[str, Any],
        tipo: Any,
    ) -> None:
        data = deepcopy(documento)
        data.pop("numero_documento", None)
        try:
            DocumentoService._preparar_datos_documento(user, data, tipo)
        except Exception:
            return
        data.pop("_requiere_incremento_consecutivo", None)
        for key, value in data.items():
            if documento.get(key) in (None, "") and value not in (None, ""):
                documento[key] = value

    @classmethod
    def _exigir_cabecera_requerida(cls, documento: dict[str, Any], tipo: Any) -> None:
        for attr, campo, etiqueta in cls._CABECERA_REQ_CAMPOS:
            if int(getattr(tipo, attr, 0) or 0) != 1:
                continue
            if documento.get(campo) not in (None, ""):
                continue
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"Este tipo de documento requiere {etiqueta}. "
                    f"¿Me lo indicas para continuar?"
                )
            )

    @staticmethod
    def _decimal_positivo(valor: Any) -> Decimal | None:
        if valor in (None, ""):
            return None
        try:
            numero = Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError):
            return None
        if numero > 0:
            return numero
        return None

    @classmethod
    def _precio_sugerido_producto(
        cls, producto: Producto, *, es_compra: bool
    ) -> Decimal | None:
        costo = cls._decimal_positivo(getattr(producto, "costo_ultimo", None))
        precio_lista = None
        lista = (
            ProductoPrecio.objects.filter(producto=producto, numero_precio=1)
            .order_by("id")
            .first()
        )
        if lista is not None:
            precio_lista = cls._decimal_positivo(lista.precio)
        if es_compra:
            return costo or precio_lista
        return precio_lista or costo

    @classmethod
    def _completar_precio_item(
        cls,
        item: dict[str, Any],
        *,
        es_compra: bool,
        idx: int,
    ) -> bool:
        """Completa precio del ítem. Retorna True si se aplicó un precio sugerido."""
        actual = cls._decimal_positivo(
            item.get("costo_unitario") if es_compra else None
        ) or cls._decimal_positivo(item.get("precio_unitario") or item.get("precio"))
        if actual is not None:
            item["precio_unitario"] = str(actual)
            return False
        producto = Producto.objects.filter(
            pk=int(item["producto"]), activo=True
        ).first()
        if producto is None:
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"Para completar el ítem #{idx}, indícame el precio unitario "
                    "del producto."
                )
            )
        sugerido = cls._precio_sugerido_producto(producto, es_compra=es_compra)
        if sugerido is None:
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"Para completar la factura, indícame el precio unitario de "
                    f"«{producto.descripcion or producto.codigo}»."
                )
            )
        item["precio_unitario"] = str(sugerido)
        return True

    @classmethod
    def _mapear_campos_precio_item(
        cls, item: dict[str, Any], *, es_compra: bool
    ) -> None:
        precio = (
            item.get("costo_unitario")
            or item.get("precio_unitario")
            or item.get("precio")
        )
        if es_compra:
            item["costo_unitario"] = str(precio) if precio not in (None, "") else precio
            item.pop("precio_unitario", None)
            item.pop("precio", None)
            return
        item["precio_unitario"] = str(precio) if precio not in (None, "") else precio
        item.pop("costo_unitario", None)
        item.pop("precio", None)

    @classmethod
    def _flujo_factura_http(
        cls,
        *,
        user: AbstractUser,
        action_name: str,
        documento: dict[str, Any],
        items: list[Any],
        confirmado: bool,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not items:
            raise IaAccionNoEjecutableError(
                motivo="la factura requiere al menos un item en params.items"
            )

        clase = IaFacturaCreacionService.ACCIONES[action_name]
        # No auto-asignar tipo/bodega: el usuario debe confirmar datos reales.
        if documento.get("tipo_de_documento") in (None, ""):
            raise IaAccionNoEjecutableError(
                motivo=(
                    "documento.tipo_de_documento es obligatorio "
                    "(indique el código o nombre del tipo de factura venta/compra)"
                )
            )

        first = items[0] if items else {}
        bodega_id = None
        if isinstance(first, dict):
            bodega_id = first.get("bodega") or first.get("bodega_id")
        if bodega_id in (None, ""):
            raise IaAccionNoEjecutableError(
                motivo=(
                    "cada ítem debe indicar bodega (nombre o prefijo). "
                    "No se asigna bodega por defecto"
                )
            )

        from ewoa.inventory.models.bodega import Bodega
        from ewoa.inventory.models.tipo_documento import TipoDocumento

        tipo_raw = documento.get("tipo_de_documento")
        if tipo_raw not in (None, "") and not es_fk_numerica(tipo_raw):
            codigo = str(tipo_raw).strip()
            tipo = (
                TipoDocumento.objects.filter(codigo__iexact=codigo, activo=True).first()
                or TipoDocumento.objects.filter(
                    descripcion__icontains=codigo, activo=True
                ).first()
            )
            if not tipo:
                raise IaAccionNoEjecutableError(
                    motivo=(
                        f"Para continuar, indícame un tipo de documento activo "
                        f"(probé con «{codigo}»)."
                    )
                )
            documento["tipo_de_documento"] = tipo.id

        normalizar_catalogos_documento_en_payload(documento)
        cls._inyectar_tercero_en_documento(documento, params or {})
        if documento.get("tercero") not in (None, ""):
            documento["tercero"] = resolver_tercero_fk(documento.get("tercero"))
        cls._inyectar_vendedor_en_documento(documento, params or {})
        if documento.get("vendedor") not in (None, ""):
            documento["vendedor"] = resolver_vendedor_fk(documento.get("vendedor"))

        try:
            tipo = TipoDocumento.objects.get(
                id=int(documento["tipo_de_documento"]), activo=True
            )
        except (TipoDocumento.DoesNotExist, TypeError, ValueError) as exc:
            raise IaAccionNoEjecutableError(
                motivo=f"tipo_de_documento inválido: {documento.get('tipo_de_documento')}"
            ) from exc
        if tipo.clase_documento != clase:
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"el tipo {tipo.codigo} no corresponde a la operación "
                    f"{action_name}"
                )
            )

        try:
            bodega_id = resolver_bodega_fk(bodega_id)
            bodega = Bodega.objects.get(id=bodega_id, activo=True)
        except IaAccionNoEjecutableError:
            raise
        except Bodega.DoesNotExist as exc:
            raise IaAccionNoEjecutableError(
                motivo=f"bodega inválida: {bodega_id}"
            ) from exc

        if documento.get("prefijo") in (None, ""):
            documento["prefijo"] = bodega.prefijo

        if documento.get("fecha") in (None, ""):
            from datetime import date

            documento["fecha"] = date.today().isoformat()

        # Campos mínimos del HTTP create
        for campo in ("tipo_de_documento", "prefijo", "fecha", "tercero"):
            if documento.get(campo) in (None, ""):
                raise IaAccionNoEjecutableError(
                    motivo=f"documento.{campo} es obligatorio"
                )

        cls._aplicar_defaults_cabecera(user=user, documento=documento, tipo=tipo)
        cls._exigir_cabecera_requerida(documento, tipo)

        es_compra = clase == TipoDocumentoConstants.CLASE_FACTURA_COMPRA
        items_norm = []
        productos_con_precio_sugerido: set[int] = set()
        for idx, raw in enumerate(items, start=1):
            if not isinstance(raw, dict):
                raise IaAccionNoEjecutableError(
                    motivo=f"item #{idx} debe ser un objeto JSON"
                )
            item = deepcopy(raw)
            normalizar_aliases_item_factura(item)
            item.pop("numero_item", None)
            item.pop("documento", None)
            item.pop("documento_id", None)
            if item.get("producto") in (None, "") and item.get("producto_id") not in (
                None,
                "",
            ):
                item["producto"] = item.pop("producto_id")
            if item.get("producto") not in (None, ""):
                item["producto"] = resolver_producto_fk(item.get("producto"), idx=idx)
            if item.get("bodega") in (None, "") and item.get("bodega_id") not in (
                None,
                "",
            ):
                item["bodega"] = item.pop("bodega_id")
            if item.get("bodega") not in (None, ""):
                item["bodega"] = resolver_bodega_fk(item.get("bodega"), idx=idx)
            for campo in ("producto", "bodega", "cantidad"):
                if item.get(campo) in (None, ""):
                    raise IaAccionNoEjecutableError(
                        motivo=f"item #{idx}: falta '{campo}' (igual que POST item HTTP)"
                    )
            precio_sugerido = cls._completar_precio_item(
                item, es_compra=es_compra, idx=idx
            )
            if precio_sugerido:
                productos_con_precio_sugerido.add(int(item["producto"]))
            cls._mapear_campos_precio_item(item, es_compra=es_compra)
            if item.get("cantidad") not in (None, ""):
                item["cantidad"] = str(item["cantidad"])
            items_norm.append(item)

        cls._validar_cabecera_documento_ia(
            user=user,
            documento=documento,
            tipo=tipo,
        )

        items_resumen, subtotal = cls._items_resumen_factura(
            items_norm,
            productos_con_precio_sugerido=productos_con_precio_sugerido,
        )
        tercero_obj = Tercero.objects.filter(
            pk=int(documento["tercero"]), activo=True
        ).first()

        resumen = {
            "entidad": "factura",
            "action_name": action_name,
            "tipo_operacion": (
                "venta"
                if clase == TipoDocumentoConstants.CLASE_FACTURA_VENTA
                else "compra"
            ),
            "tipo_documento": {
                "id": tipo.id,
                "codigo": tipo.codigo,
                "descripcion": tipo.descripcion,
            },
            "tercero": (
                {
                    "id": tercero_obj.id,
                    "identificacion": tercero_obj.identificacion,
                    "nombre": tercero_obj.nombre_completo,
                }
                if tercero_obj
                else None
            ),
            "prefijo": documento.get("prefijo"),
            "vendedor": documento.get("vendedor"),
            "bodega": {
                "id": bodega.id,
                "prefijo": bodega.prefijo,
                "descripcion": bodega.descripcion,
            },
            "documento": documento,
            "items": items_resumen,
            "total_estimado": str(subtotal.quantize(Decimal("0.01"))),
            "estado_pago_esperado": "Sin pagar",
            "nota": (
                "Se creará pendiente de pago. Sin cobro ni envío a DIAN en este paso."
            ),
        }
        accion_propuesta = {
            "action_name": action_name,
            "params": {"documento": documento, "items": items_norm},
        }
        if not confirmado:
            n_items = len(items_norm)
            tercero_txt = ""
            if tercero_obj:
                tercero_txt = (
                    f" para {tercero_obj.nombre_completo} "
                    f"({tercero_obj.identificacion})"
                )
            precio_sugerido_txt = ""
            if productos_con_precio_sugerido:
                detalles = []
                for fila in items_resumen:
                    if not fila.get("precio_sugerido"):
                        continue
                    precio_fmt = formato_colombiano(
                        Decimal(str(fila.get("precio_unitario") or "0"))
                    )
                    detalles.append(f"{fila.get('descripcion')}: ${precio_fmt}")
                if detalles:
                    precio_sugerido_txt = (
                        f" Precio sugerido del catálogo: {'; '.join(detalles)}."
                    )
            return json_safe_value(
                {
                    "status": "pending_confirmation",
                    "message": (
                        f"Propongo crear la factura de {resumen['tipo_operacion']} "
                        f"tipo {tipo.codigo} ({tipo.descripcion}), "
                        f"prefijo {documento.get('prefijo')}, "
                        f"bodega {bodega.descripcion}{tercero_txt}, "
                        f"con {n_items} ítem(s), pendiente de pago."
                        f"{precio_sugerido_txt} ¿Confirmas?"
                    ),
                    "resumen": resumen,
                    "accion_propuesta": accion_propuesta,
                }
            )

        return cls._crear_factura_http(
            user=user,
            documento=documento,
            items=items_norm,
            resumen=resumen,
        )

    @staticmethod
    def _items_resumen_factura(
        items_norm: list[dict[str, Any]],
        *,
        productos_con_precio_sugerido: set[int] | None = None,
    ) -> tuple[list[dict[str, Any]], Decimal]:
        """Enriquece ítems para la tarjeta de confirmación (descripción, precio, subtotal)."""
        items_resumen: list[dict[str, Any]] = []
        subtotal = Decimal("0")
        sugeridos = productos_con_precio_sugerido or set()
        for item in items_norm:
            producto_id = int(item["producto"])
            producto = Producto.objects.filter(pk=producto_id, activo=True).first()
            try:
                cantidad = Decimal(str(item.get("cantidad", "0")))
            except (InvalidOperation, TypeError, ValueError):
                cantidad = Decimal("0")
            precio_raw = (
                item.get("costo_unitario")
                or item.get("precio_unitario")
                or item.get("precio")
                or "0"
            )
            try:
                precio = Decimal(str(precio_raw))
            except (InvalidOperation, TypeError, ValueError):
                precio = Decimal("0")
            linea = (cantidad * precio).quantize(Decimal("0.01"))
            subtotal += linea
            descripcion = (
                producto.descripcion if producto else f"Producto {producto_id}"
            )
            items_resumen.append(
                {
                    "producto_id": producto_id,
                    "codigo": producto.codigo if producto else "",
                    "descripcion": descripcion,
                    "cantidad": str(cantidad),
                    "precio_unitario": str(precio),
                    "costo_unitario": str(precio),
                    "precio_sugerido": producto_id in sugeridos,
                    "subtotal": str(linea),
                    "bodega_id": item.get("bodega"),
                }
            )
        return items_resumen, subtotal

    @staticmethod
    def _validar_cabecera_documento_ia(
        *,
        user: AbstractUser,
        documento: dict[str, Any],
        tipo: Any,
    ) -> None:
        """
        Valida cabecera como POST /api/documentos/: el consecutivo asigna
        numero_documento; Nefer no debe enviarlo.
        """
        data = deepcopy(documento)
        data.pop("numero_documento", None)
        DocumentoService.validate_required_fields(data)
        DocumentoService.validate_prefijo(data["prefijo"])
        DocumentoService.validate_fecha_periodo(data["fecha"])
        DocumentoService._validar_campos_opcionales(data, tipo)
        data = DocumentoService._preparar_datos_documento(user, data, tipo)
        data.pop("_requiere_incremento_consecutivo", None)
        doc_ser = DocumentoSerializer(data=data)
        if not doc_ser.is_valid():
            raise ValidationError(doc_ser.errors)

    @classmethod
    @atomic_tenant
    def _crear_factura_http(
        cls,
        *,
        user: AbstractUser,
        documento: dict[str, Any],
        items: list[dict[str, Any]],
        resumen: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            result = DocumentoService.crear_documento(
                user, DocumentoSerializer(data=documento)
            )
            documento_id = result["data"]["id"]
            for idx, item in enumerate(items, start=1):
                payload_item = {
                    **item,
                    "documento": documento_id,
                    "numero_item": idx,
                }
                payload_item.pop("producto_id", None)
                payload_item.pop("bodega_id", None)
                es_compra = str(resumen.get("tipo_operacion") or "") == "compra"
                cls._mapear_campos_precio_item(payload_item, es_compra=es_compra)
                DocumentoItemService.crear_item(
                    user, DocumentoItemSerializer(data=payload_item)
                )
            doc = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Exception as exc:
            tipo_doc = (resumen.get("tipo_documento") or {}).get("codigo", "")
            bodega_nombre = (resumen.get("bodega") or {}).get("descripcion", "")
            raise IaAccionNoEjecutableError(
                motivo=mensaje_desde_exc(
                    exc,
                    tipo_documento_codigo=str(tipo_doc or ""),
                    bodega_nombre=str(bodega_nombre or ""),
                )
            ) from exc

        numero = f"{doc.prefijo}-{doc.numero_documento}"
        estado_pago = (
            "Sin pagar"
            if doc.estado_pago == EstadoPagoChoices.SIN_PAGAR
            else str(doc.get_estado_pago_display())
        )
        total_fmt = formato_colombiano(doc.tot_gran_total)
        message = (
            f"Factura {numero} creada correctamente. "
            f"Total: ${total_fmt}. Estado de pago: {estado_pago}."
        )
        return {
            "status": "created",
            "message": message,
            "entidad": "factura",
            "documento_id": doc.id,
            "numero_documento": numero,
            "total": total_fmt,
            "estado_pago": estado_pago,
            "estado_pago_codigo": doc.estado_pago,
            "resumen": {
                **resumen,
                "numero_documento": numero,
                "total": total_fmt,
            },
        }
