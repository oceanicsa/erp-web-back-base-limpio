"""Creación de facturas de venta/compra pendientes desde OceanicIA."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.fk_resolver_service import (
    resolver_bodega_fk,
    resolver_producto_fk,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento, EstadoPagoChoices
from ewoa.inventory.models.productos import Producto, ProductoPrecio
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.utils.formatters import formato_colombiano


class _PayloadSerializer:
    """Adaptador mínimo para DocumentoService / DocumentoItemService."""

    def __init__(self, data: dict[str, Any]):
        self.initial_data = data


@dataclass(frozen=True)
class _ItemResuelto:
    producto: Producto
    cantidad: Decimal
    precio_unitario: Decimal
    bodega: Bodega


class IaFacturaCreacionService:
    """
    Valida y crea facturas SIN pagar / EN edición vía el flujo estándar de inventario.

    No cobra, no envía a DIAN: el documento queda pendiente para pagar en ERP/POS.
    """

    ACCIONES = {
        "crear_factura_venta": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "crear_factura_compra": TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    }

    @classmethod
    def ejecutar(
        cls,
        *,
        user: AbstractUser,
        action_name: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        clase = cls.ACCIONES.get(action_name)
        if clase is None:
            raise IaAccionNoEjecutableError(
                motivo=f"acción de factura no soportada: {action_name}"
            )

        confirmado = bool(params.get("confirmado"))
        try:
            contexto = cls._resolver_contexto(
                user=user,
                clase_documento=clase,
                params=params,
            )
        except IaAccionNoEjecutableError:
            raise
        except Exception as exc:
            raise IaAccionNoEjecutableError(motivo=str(exc)) from exc

        resumen = cls._armar_resumen(action_name=action_name, contexto=contexto)
        if not confirmado:
            return {
                "status": "pending_confirmation",
                "message": cls._mensaje_resumen(resumen),
                "resumen": resumen,
                "accion_propuesta": {
                    "action_name": action_name,
                    "params": cls._params_canonicos(contexto, params),
                },
            }

        return cls._crear_documento(user=user, contexto=contexto, resumen=resumen)

    @classmethod
    def _resolver_contexto(
        cls,
        *,
        user: AbstractUser,
        clase_documento: int,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        del user
        tipo = cls._resolver_tipo_documento(
            clase_documento=clase_documento,
            tipo_documento_id=params.get("tipo_documento_id"),
        )
        tercero = cls._resolver_tercero(params)
        vendedor = cls._resolver_vendedor(params, tipo_documento=tipo)
        bodega_default = cls._resolver_bodega(
            params.get("bodega_id") or params.get("bodega")
        )
        prefijo = str(params.get("prefijo") or "").strip() or bodega_default.prefijo
        fecha = cls._resolver_fecha(params.get("fecha"))
        items = cls._resolver_items(
            params.get("items"),
            bodega_default=bodega_default,
            es_compra=clase_documento in TipoDocumentoConstants.get_clases_compra(),
        )
        if not items:
            raise IaAccionNoEjecutableError(
                motivo="debe indicar al menos un producto con cantidad"
            )

        return {
            "clase_documento": clase_documento,
            "es_compra": clase_documento in TipoDocumentoConstants.get_clases_compra(),
            "tipo_documento": tipo,
            "tercero": tercero,
            "vendedor": vendedor,
            "bodega": bodega_default,
            "prefijo": prefijo,
            "fecha": fecha,
            "items": items,
            "observaciones": str(params.get("observaciones") or "").strip(),
            "documento_externo": str(params.get("documento_externo") or "").strip(),
            "forma_de_pago_id": params.get("forma_de_pago_id"),
        }

    @staticmethod
    def _resolver_tipo_documento(
        *,
        clase_documento: int,
        tipo_documento_id: Any,
    ) -> TipoDocumento:
        if tipo_documento_id not in (None, ""):
            try:
                tipo = TipoDocumento.objects.get(id=int(tipo_documento_id))
            except (TipoDocumento.DoesNotExist, TypeError, ValueError) as exc:
                raise IaAccionNoEjecutableError(
                    motivo=f"tipo de documento inválido: {tipo_documento_id}"
                ) from exc
            if tipo.clase_documento != clase_documento:
                raise IaAccionNoEjecutableError(
                    motivo=(
                        f"el tipo de documento {tipo.codigo} no corresponde a la "
                        f"clase solicitada"
                    )
                )
            if not tipo.activo:
                raise IaAccionNoEjecutableError(
                    motivo=f"el tipo de documento {tipo.codigo} está inactivo"
                )
            return tipo

        raise IaAccionNoEjecutableError(
            motivo=(
                "debe indicar tipo_documento_id "
                "(no se elige un tipo de documento por defecto)"
            )
        )

    @staticmethod
    def _resolver_tercero(params: dict[str, Any]) -> Tercero:
        from ewoa.ia.services.fk_resolver_service import resolver_tercero_fk

        tercero_id = params.get("tercero_id")
        identificacion = params.get("tercero_identificacion")
        nombre = params.get("tercero_nombre")

        if tercero_id not in (None, ""):
            valor = tercero_id
        elif identificacion not in (None, ""):
            valor = str(identificacion).strip()
        elif nombre not in (None, ""):
            valor = str(nombre).strip()
        else:
            raise IaAccionNoEjecutableError(
                motivo=(
                    "debe indicar el tercero (cliente/proveedor) por id, "
                    "identificación o nombre"
                )
            )

        pk = resolver_tercero_fk(valor)
        return Tercero.objects.get(pk=pk)

    @staticmethod
    def _resolver_vendedor(
        params: dict[str, Any],
        *,
        tipo_documento: TipoDocumento,
    ) -> Vendedores | None:
        vendedor_id = params.get("vendedor_id")
        if vendedor_id not in (None, ""):
            try:
                vendedor = Vendedores.objects.get(id=int(vendedor_id))
            except (Vendedores.DoesNotExist, TypeError, ValueError) as exc:
                raise IaAccionNoEjecutableError(
                    motivo=f"vendedor no encontrado: {vendedor_id}"
                ) from exc
            if not vendedor.activo:
                raise IaAccionNoEjecutableError(
                    motivo="el vendedor indicado está inactivo"
                )
            return vendedor

        identificacion = str(params.get("vendedor_identificacion") or "").strip()
        if identificacion:
            vendedor = Vendedores.objects.filter(
                identificacion__iexact=identificacion,
                activo=True,
            ).first()
            if not vendedor:
                raise IaAccionNoEjecutableError(
                    motivo=(
                        f"no hay vendedor activo con identificación '{identificacion}'"
                    )
                )
            return vendedor

        nombre = str(params.get("vendedor_nombre") or "").strip()
        if nombre:
            matches = list(
                Vendedores.objects.filter(
                    activo=True, nombre__icontains=nombre
                ).order_by("id")[:6]
            )
            if not matches:
                raise IaAccionNoEjecutableError(
                    motivo=f"no se encontró vendedor activo con nombre '{nombre}'"
                )
            if len(matches) > 1:
                opciones = ", ".join(v.nombre for v in matches[:5])
                raise IaAccionNoEjecutableError(
                    motivo=(
                        f"hay varios vendedores que coinciden con '{nombre}': {opciones}. "
                        "Indica cuál usando el nombre completo."
                    )
                )
            return matches[0]

        if getattr(tipo_documento, "cab_req_vendedor", 0) == 1:
            raise IaAccionNoEjecutableError(
                motivo=(
                    "Para completar la factura, este tipo de documento requiere "
                    "el vendedor. ¿Me indicas el nombre?"
                )
            )
        return None

    @staticmethod
    def _resolver_bodega(raw: Any) -> Bodega:
        if raw in (None, ""):
            raise IaAccionNoEjecutableError(
                motivo="debe indicar bodega (nombre, prefijo o bodega_id)"
            )
        bodega_id = resolver_bodega_fk(raw)
        try:
            bodega = Bodega.objects.get(id=bodega_id, activo=True)
        except Bodega.DoesNotExist as exc:
            raise IaAccionNoEjecutableError(
                motivo=f"bodega no encontrada: {raw}"
            ) from exc
        return bodega

    @staticmethod
    def _resolver_fecha(raw: Any) -> date:
        if raw in (None, ""):
            return date.today()
        if isinstance(raw, date):
            return raw
        try:
            return date.fromisoformat(str(raw)[:10])
        except ValueError as exc:
            raise IaAccionNoEjecutableError(
                motivo=f"fecha inválida '{raw}' (use YYYY-MM-DD)"
            ) from exc

    @classmethod
    def _resolver_items(
        cls,
        raw_items: Any,
        *,
        bodega_default: Bodega,
        es_compra: bool,
    ) -> list[_ItemResuelto]:
        if not isinstance(raw_items, list):
            raise IaAccionNoEjecutableError(
                motivo="items debe ser una lista de productos con cantidad"
            )

        resueltos: list[_ItemResuelto] = []
        for idx, raw in enumerate(raw_items, start=1):
            if not isinstance(raw, dict):
                raise IaAccionNoEjecutableError(
                    motivo=f"item #{idx} inválido: se esperaba un objeto"
                )
            producto = cls._resolver_producto(raw, idx=idx)
            cantidad = cls._parse_cantidad(raw.get("cantidad"), idx=idx)
            bodega_raw = raw.get("bodega_id") or raw.get("bodega")
            bodega = (
                cls._resolver_bodega(bodega_raw)
                if bodega_raw not in (None, "")
                else bodega_default
            )
            precio = cls._resolver_precio(
                raw=raw,
                producto=producto,
                es_compra=es_compra,
                idx=idx,
            )
            resueltos.append(
                _ItemResuelto(
                    producto=producto,
                    cantidad=cantidad,
                    precio_unitario=precio,
                    bodega=bodega,
                )
            )
        return resueltos

    @staticmethod
    def _resolver_producto(raw: dict[str, Any], *, idx: int) -> Producto:
        producto_id = raw.get("producto_id")
        if producto_id not in (None, ""):
            try:
                producto = Producto.objects.get(id=int(producto_id))
            except (Producto.DoesNotExist, TypeError, ValueError) as exc:
                raise IaAccionNoEjecutableError(
                    motivo=f"item #{idx}: producto no encontrado ({producto_id})"
                ) from exc
            if not producto.activo:
                raise IaAccionNoEjecutableError(
                    motivo=f"item #{idx}: el producto {producto.codigo} está inactivo"
                )
            return producto

        codigo = str(raw.get("producto_codigo") or "").strip()
        if codigo:
            producto = Producto.objects.filter(
                codigo__iexact=codigo, activo=True
            ).first()
            if not producto:
                raise IaAccionNoEjecutableError(
                    motivo=f"item #{idx}: no hay producto activo con código '{codigo}'"
                )
            return producto

        referencia = str(raw.get("producto_referencia") or "").strip()
        if referencia:
            matches = list(
                Producto.objects.filter(
                    referencia__iexact=referencia, activo=True
                ).order_by("id")[:6]
            )
            if not matches:
                raise IaAccionNoEjecutableError(
                    motivo=(
                        f"item #{idx}: no hay producto activo con referencia "
                        f"'{referencia}'"
                    )
                )
            if len(matches) > 1:
                opciones = ", ".join(
                    f"«{p.codigo}» {p.descripcion}" for p in matches[:5]
                )
                raise IaAccionNoEjecutableError(
                    motivo=(
                        f"item #{idx}: varias referencias «{referencia}»: {opciones}. "
                        "Indica cuál usando el código o nombre completo del producto."
                    )
                )
            return matches[0]

        descripcion = str(
            raw.get("producto_descripcion") or raw.get("producto") or ""
        ).strip()
        if descripcion:
            return Producto.objects.get(id=resolver_producto_fk(descripcion, idx=idx))

        raise IaAccionNoEjecutableError(
            motivo=(f"item #{idx}: indica el producto por nombre, código o referencia.")
        )

    @staticmethod
    def _parse_cantidad(raw: Any, *, idx: int) -> Decimal:
        try:
            cantidad = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise IaAccionNoEjecutableError(
                motivo=f"item #{idx}: cantidad inválida '{raw}'"
            ) from exc
        if cantidad <= 0:
            raise IaAccionNoEjecutableError(
                motivo=f"item #{idx}: la cantidad debe ser mayor que cero"
            )
        return cantidad

    @staticmethod
    def _resolver_precio(
        *,
        raw: dict[str, Any],
        producto: Producto,
        es_compra: bool,
        idx: int,
    ) -> Decimal:
        if raw.get("precio_unitario") not in (None, "") or raw.get(
            "costo_unitario"
        ) not in (None, ""):
            bruto = raw.get("precio_unitario")
            if bruto in (None, ""):
                bruto = raw.get("costo_unitario")
            try:
                precio = Decimal(str(bruto))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise IaAccionNoEjecutableError(
                    motivo=f"item #{idx}: precio_unitario inválido"
                ) from exc
            if precio < 0:
                raise IaAccionNoEjecutableError(
                    motivo=f"item #{idx}: el precio no puede ser negativo"
                )
            return precio

        if es_compra:
            costo = producto.costo_ultimo
            if costo is not None and Decimal(str(costo)) > 0:
                return Decimal(str(costo))

        precio_lista = (
            ProductoPrecio.objects.filter(producto=producto, numero_precio=1)
            .order_by("id")
            .first()
        )
        if precio_lista is not None and Decimal(str(precio_lista.precio)) > 0:
            return Decimal(str(precio_lista.precio))

        if not es_compra:
            costo = producto.costo_ultimo
            if costo is not None and Decimal(str(costo)) > 0:
                return Decimal(str(costo))

        raise IaAccionNoEjecutableError(
            motivo=(
                f"Para completar el ítem #{idx}, indícame el precio unitario de "
                f"{producto.codigo}."
            )
        )

    @classmethod
    def _params_canonicos(
        cls,
        contexto: dict[str, Any],
        params_originales: dict[str, Any],
    ) -> dict[str, Any]:
        """Params estables para confirmar (preferir IDs resueltos)."""
        items = [
            {
                "producto_id": item.producto.id,
                "cantidad": str(item.cantidad),
                "precio_unitario": str(item.precio_unitario),
                "bodega_id": item.bodega.id,
            }
            for item in contexto["items"]
        ]
        canonicos: dict[str, Any] = {
            "tercero_id": contexto["tercero"].id,
            "tipo_documento_id": contexto["tipo_documento"].id,
            "bodega_id": contexto["bodega"].id,
            "prefijo": contexto["prefijo"],
            "fecha": contexto["fecha"].isoformat(),
            "items": items,
        }
        if contexto["vendedor"] is not None:
            canonicos["vendedor_id"] = contexto["vendedor"].id
        if contexto["observaciones"]:
            canonicos["observaciones"] = contexto["observaciones"]
        if contexto["documento_externo"]:
            canonicos["documento_externo"] = contexto["documento_externo"]
        if params_originales.get("forma_de_pago_id") not in (None, ""):
            canonicos["forma_de_pago_id"] = params_originales["forma_de_pago_id"]
        return canonicos

    @classmethod
    def _armar_resumen(
        cls,
        *,
        action_name: str,
        contexto: dict[str, Any],
    ) -> dict[str, Any]:
        items_resumen = []
        subtotal = Decimal("0")
        for item in contexto["items"]:
            linea = (item.cantidad * item.precio_unitario).quantize(Decimal("0.01"))
            subtotal += linea
            items_resumen.append(
                {
                    "producto_id": item.producto.id,
                    "codigo": item.producto.codigo,
                    "descripcion": item.producto.descripcion,
                    "cantidad": str(item.cantidad),
                    "precio_unitario": str(item.precio_unitario),
                    "subtotal": str(linea),
                    "bodega_id": item.bodega.id,
                    "bodega": item.bodega.descripcion,
                }
            )

        tercero = contexto["tercero"]
        vendedor = contexto["vendedor"]
        tipo = contexto["tipo_documento"]
        return {
            "action_name": action_name,
            "tipo_operacion": (
                "venta"
                if contexto["clase_documento"]
                == TipoDocumentoConstants.CLASE_FACTURA_VENTA
                else "compra"
            ),
            "tipo_documento": {
                "id": tipo.id,
                "codigo": tipo.codigo,
                "descripcion": tipo.descripcion,
            },
            "tercero": {
                "id": tercero.id,
                "identificacion": tercero.identificacion,
                "nombre": tercero.nombre_completo,
            },
            "vendedor": (
                {
                    "id": vendedor.id,
                    "nombre": vendedor.nombre,
                    "identificacion": vendedor.identificacion,
                }
                if vendedor
                else None
            ),
            "prefijo": contexto["prefijo"],
            "fecha": contexto["fecha"].isoformat(),
            "bodega": {
                "id": contexto["bodega"].id,
                "descripcion": contexto["bodega"].descripcion,
                "prefijo": contexto["bodega"].prefijo,
            },
            "items": items_resumen,
            "total_estimado": str(subtotal.quantize(Decimal("0.01"))),
            "estado_pago_esperado": "Sin pagar",
            "nota": (
                "La factura se creará pendiente de pago. "
                "No se registrará cobro ni envío a DIAN en este paso."
            ),
        }

    @staticmethod
    def _mensaje_resumen(resumen: dict[str, Any]) -> str:
        tipo = resumen["tipo_operacion"]
        tercero = resumen["tercero"]["nombre"]
        total = resumen["total_estimado"]
        lineas = []
        for item in resumen["items"]:
            lineas.append(
                f"- {item['cantidad']} x {item['descripcion']} "
                f"(${item['precio_unitario']})"
            )
        detalle = "\n".join(lineas)
        return (
            f"Propongo crear una factura de {tipo} para {tercero} "
            f"por un total estimado de ${total}, pendiente de pago:\n"
            f"{detalle}\n\n"
            "¿Confirmas la creación?"
        )

    @classmethod
    @atomic_tenant
    def _crear_documento(
        cls,
        *,
        user: AbstractUser,
        contexto: dict[str, Any],
        resumen: dict[str, Any],
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "tipo_de_documento": contexto["tipo_documento"].id,
            "prefijo": contexto["prefijo"],
            "fecha": contexto["fecha"].isoformat(),
            "tercero": contexto["tercero"].id,
        }
        if contexto["vendedor"] is not None:
            payload["vendedor"] = contexto["vendedor"].id
        if contexto["observaciones"]:
            payload["observaciones"] = contexto["observaciones"]
        if contexto["documento_externo"]:
            payload["documento_externo"] = contexto["documento_externo"]
        if contexto.get("forma_de_pago_id") not in (None, ""):
            payload["forma_de_pago"] = contexto["forma_de_pago_id"]

        try:
            result = DocumentoService.crear_documento(user, _PayloadSerializer(payload))
            documento_id = result["data"]["id"]
            for item in contexto["items"]:
                item_payload: dict[str, Any] = {
                    "documento": documento_id,
                    "bodega": item.bodega.id,
                    "producto": item.producto.id,
                    "cantidad": str(item.cantidad),
                }
                if contexto.get("es_compra"):
                    item_payload["costo_unitario"] = str(item.precio_unitario)
                else:
                    item_payload["precio_unitario"] = str(item.precio_unitario)
                DocumentoItemService.crear_item(
                    user,
                    _PayloadSerializer(item_payload),
                )
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except IaAccionNoEjecutableError:
            raise
        except Exception as exc:
            raise IaAccionNoEjecutableError(
                motivo=f"error al crear la factura: {exc}"
            ) from exc

        numero = f"{documento.prefijo}-{documento.numero_documento}"
        estado_pago = (
            "Sin pagar"
            if documento.estado_pago == EstadoPagoChoices.SIN_PAGAR
            else str(documento.get_estado_pago_display())
        )
        total_fmt = formato_colombiano(documento.tot_gran_total)
        message = (
            f"Factura {numero} creada correctamente. "
            f"Total: ${total_fmt}. Estado de pago: {estado_pago}."
        )
        return {
            "status": "created",
            "message": message,
            "documento_id": documento.id,
            "numero_documento": numero,
            "prefijo": documento.prefijo,
            "numero": documento.numero_documento,
            "total": total_fmt,
            "estado_pago": estado_pago,
            "estado_pago_codigo": documento.estado_pago,
            "estado_edicion": documento.estado_edicion,
            "resumen": {
                **resumen,
                "total": total_fmt,
                "numero_documento": numero,
            },
        }
