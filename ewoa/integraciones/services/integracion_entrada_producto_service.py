"""
Aplica lote de productos (Entrada push) con el mismo flujo que ProductoViewSet.create.
"""

from __future__ import annotations

from typing import Any

from django.db import DatabaseError, OperationalError

from ewoa.integraciones.constants import OPERACION_PRODUCTOS_CREAR
from ewoa.integraciones.errors.errores_integracion import (
    IntegracionNegocioError,
    IntegracionTransitorioError,
)
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.services.error_detalle_util import (
    mensaje_usuario_desde_excepcion,
)
from ewoa.integraciones.services.integracion_entrada_producto_payload import (
    normalizar_payload_producto_entrada,
)
from ewoa.integraciones.services.integracion_usuario_service import (
    obtener_usuario_para_integracion,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.inventory.errors.errores_producto import ProductoError
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.serializers.productos import ProductoSerializer
from ewoa.inventory.services.producto_services import ProductoService


class IntegracionEntradaProductoService:
    @classmethod
    def aplicar_mensaje(
        cls,
        *,
        cliente: IntegracionCliente,
        llave_idempotencia: str,
        productos: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not productos:
            raise IntegracionNegocioError("Payload sin productos")

        db_alias = alias_bd_empresa(cliente.empresa_id)
        user = obtener_usuario_para_integracion(
            cliente,
            db_alias=db_alias,
            operacion=OPERACION_PRODUCTOS_CREAR,
        )
        creados: list[int] = []

        for raw in productos:
            pid = cls._aplicar_uno(user=user, raw=raw, db_alias=db_alias)
            creados.append(pid)

        return {
            "tipo": "producto",
            "recurso_id": creados[0],
            "productos_procesados": creados,
        }

    @classmethod
    def _aplicar_uno(cls, *, user, raw: dict[str, Any], db_alias: str) -> int:
        payload = normalizar_payload_producto_entrada(raw, db_alias=db_alias)
        codigo = str(payload.get("codigo") or "").strip()
        if not codigo:
            raise IntegracionNegocioError("Falta codigo del producto")

        existente = (
            Producto.objects.using(db_alias).filter(codigo=codigo, activo=True).first()
        )
        if existente:
            raise IntegracionNegocioError(
                f"Ya existe un producto con código {codigo} (id={existente.id})",
                code="INTEGRACION_PRODUCTO_DUPLICADO",
            )

        data, precios_data, etiquetas_data, codigos_barra_data = (
            ProductoService.extract_request_data(payload)
        )
        serializer = ProductoSerializer(data=data)
        try:
            out = ProductoService.create_producto(
                user,
                serializer,
                precios_data,
                etiquetas_data,
                codigos_barra_data,
            )
        except ProductoError as exc:
            raise IntegracionNegocioError(
                mensaje_usuario_desde_excepcion(exc),
                code="INTEGRACION_PRODUCTO",
            ) from exc
        except (OperationalError, DatabaseError) as exc:
            raise IntegracionTransitorioError(str(exc)) from exc

        pid = out.get("data", {}).get("id")
        if not pid:
            raise IntegracionNegocioError("No se pudo crear el producto")
        return int(pid)
