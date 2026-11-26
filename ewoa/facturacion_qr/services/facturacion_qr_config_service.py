"""
Configuración tienda virtual / catálogo.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.facturacion_qr.constants import (
    CAMPOS_OPCIONALES_VALIDOS,
    ModoPublicacionChoices,
)
from ewoa.facturacion_qr.errors.errores_facturacion_qr import (
    FacturacionQrModoTiendaError,
    FacturacionQrTipoDocumentoError,
    FacturacionQrValidationError,
)
from ewoa.facturacion_qr.models import (
    FacturacionQrConfig,
    FacturacionQrProductoPublicado,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.utils.producto_usar_en_facturacion import (
    q_producto_habilitado_usar_en_facturacion,
)
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.pos_qr.services.qr_settings import (
    existe_forma_pago_qr,
    get_forma_pago_qr,
    is_pasarela_wompi_lista,
)


class FacturacionQrConfigService:
    @staticmethod
    def get_or_create_config() -> FacturacionQrConfig:
        config, _ = FacturacionQrConfig.objects.get_or_create(
            pk=1,
            defaults={"modo": ModoPublicacionChoices.DESACTIVADO},
        )
        return config

    @classmethod
    def _validar_tipo_documento_venta(cls, tipo_id: int) -> TipoDocumento:
        tipo = TipoDocumento.objects.filter(pk=tipo_id, activo=True).first()
        if not tipo:
            raise FacturacionQrTipoDocumentoError(
                message="Tipo de documento no encontrado o inactivo",
                solution="Seleccione un tipo de documento activo",
            )
        if tipo.clase_documento != TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            raise FacturacionQrTipoDocumentoError(
                message="El tipo de documento debe ser Factura de venta",
                solution="Elija un tipo con clase Factura de venta",
            )
        return tipo

    @classmethod
    def _normalizar_campos_opcionales(cls, raw: Any) -> list[str]:
        if raw is None:
            return []
        if not isinstance(raw, list):
            raise FacturacionQrValidationError(
                detail={
                    "message": "Formato inválido en campos opcionales",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "message": (
                                "campos_opcionales_formulario debe ser una lista"
                            ),
                            "field": "campos_opcionales_formulario",
                        }
                    ],
                }
            )
        out: list[str] = []
        for item in raw:
            key = str(item).strip()
            if not key:
                continue
            if key not in CAMPOS_OPCIONALES_VALIDOS:
                raise FacturacionQrValidationError(
                    detail={
                        "message": f"Campo opcional no válido: {key}",
                        "errors": [
                            {
                                "code": "FQR_002",
                                "message": f"Valor no permitido: {key}",
                                "field": "campos_opcionales_formulario",
                            }
                        ],
                    }
                )
            if key not in out:
                out.append(key)
        return out

    @classmethod
    def _validar_fk_config(cls, fk_field: str, val: Any) -> int | None:
        if val is None or str(val).strip() == "":
            return None
        pk = int(val)
        if pk <= 0:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Identificador inválido",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "field": fk_field,
                        }
                    ],
                }
            )
        from ewoa.common.models.domiciliario import Domiciliario
        from ewoa.common.models.vendedor import Vendedores
        from ewoa.inventory.models.bodega import Bodega
        from ewoa.inventory.models.forma_pago import FormaDePago

        model_map = {
            "forma_pago_id": (FormaDePago, "forma_pago_id"),
            "bodega_id": (Bodega, "bodega_id"),
            "vendedor_id": (Vendedores, "vendedor_id"),
            "domiciliario_id": (Domiciliario, "domiciliario_id"),
        }
        model, field = model_map[fk_field]
        if not model.objects.filter(pk=pk).exists():
            raise FacturacionQrValidationError(
                detail={
                    "message": "Referencia no encontrada",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "message": f"No existe el registro {pk}",
                            "field": field,
                        }
                    ],
                }
            )
        return pk

    @classmethod
    def _validar_modo_tienda(cls, config: FacturacionQrConfig) -> None:
        if not config.tipo_documento_id:
            raise FacturacionQrModoTiendaError(
                message=(
                    "Debe seleccionar el tipo de documento para la tienda virtual"
                ),
                solution=(
                    "Configure un tipo Factura de venta antes de activar "
                    "ventas en línea"
                ),
                field="tipo_documento",
            )
        if not config.bodega_id:
            raise FacturacionQrModoTiendaError(
                message="Debe seleccionar la bodega para registrar las ventas",
                solution="Asigne la bodega desde la configuración de la tienda virtual",
                field="bodega",
            )
        if not is_pasarela_wompi_lista():
            raise FacturacionQrModoTiendaError(
                message="Portal Pagos / Wompi no está listo",
                solution="Valide las credenciales Wompi en Portal Pagos",
                field="pasarela_wompi",
            )
        if not config.forma_pago_id:
            forma_qr = get_forma_pago_qr()
            if forma_qr is None:
                raise FacturacionQrModoTiendaError(
                    message="Falta forma de pago para registrar la venta",
                    solution=(
                        "Configure una forma de pago o la forma «QR» en el catálogo"
                    ),
                    field="forma_pago",
                )
        cab_req = int(getattr(config.tipo_documento, "cab_req_domicilio", 0) or 0)
        if cab_req and not config.domiciliario_id:
            raise FacturacionQrModoTiendaError(
                message="Debe seleccionar el domiciliario",
                solution=(
                    "La factura de venta usa domicilio; asigne un domiciliario "
                    "en la configuración de la tienda"
                ),
                field="domiciliario",
            )

    @classmethod
    def checkout_config_publica(cls, config: FacturacionQrConfig) -> dict[str, Any]:
        campos = list(config.campos_opcionales_formulario or [])
        cab_req = 0
        if config.tipo_documento_id:
            tipo = config.tipo_documento
            if tipo is not None:
                cab_req = int(getattr(tipo, "cab_req_domicilio", 0) or 0)
        if cab_req and "direccion" not in campos:
            campos.append("direccion")
        return {
            "campos_opcionales_formulario": campos,
            "direccion_obligatoria": cab_req != 0,
            "pasarela_wompi_lista": is_pasarela_wompi_lista(),
        }

    @classmethod
    def _sync_productos_publicados(
        cls,
        config: FacturacionQrConfig,
        producto_ids: list[int] | None,
    ) -> None:
        if producto_ids is None:
            return
        ids = sorted({int(x) for x in producto_ids if int(x) > 0})
        if not ids and not config.todos_los_productos:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Seleccione al menos un producto",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "message": "La lista de productos no puede estar vacía",
                            "field": "producto_ids",
                        }
                    ],
                }
            )
        activos = set(
            Producto.objects.filter(
                pk__in=ids,
                activo=True,
            )
            .filter(q_producto_habilitado_usar_en_facturacion())
            .values_list("pk", flat=True)
        )
        faltantes = set(ids) - activos
        if faltantes:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Hay productos inválidos en la selección",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "message": f"Productos no válidos: {sorted(faltantes)}",
                            "field": "producto_ids",
                        }
                    ],
                }
            )
        FacturacionQrProductoPublicado.objects.filter(config=config).exclude(
            producto_id__in=ids
        ).delete()
        existentes = set(
            FacturacionQrProductoPublicado.objects.filter(config=config).values_list(
                "producto_id", flat=True
            )
        )
        for pid in ids:
            if pid not in existentes:
                FacturacionQrProductoPublicado.objects.create(
                    config=config, producto_id=pid
                )

    @classmethod
    def serializar(cls, config: FacturacionQrConfig) -> dict[str, Any]:
        producto_ids = list(
            FacturacionQrProductoPublicado.objects.filter(config=config)
            .order_by("producto_id")
            .values_list("producto_id", flat=True)
        )
        publicado = config.modo != ModoPublicacionChoices.DESACTIVADO
        return {
            "modo": config.modo,
            "tipo_documento_id": config.tipo_documento_id,
            "forma_pago_id": config.forma_pago_id,
            "bodega_id": config.bodega_id,
            "vendedor_id": config.vendedor_id,
            "domiciliario_id": config.domiciliario_id,
            "todos_los_productos": config.todos_los_productos,
            "producto_ids": producto_ids,
            "campos_opcionales_formulario": list(
                config.campos_opcionales_formulario or []
            ),
            "publicado": publicado,
            "pasarela_wompi_lista": is_pasarela_wompi_lista(),
            "forma_pago_qr_lista": existe_forma_pago_qr(),
            "puede_activar_tienda": cls._puede_activar_tienda_preview(config),
            "updated_at": config.updated_at.isoformat() if config.updated_at else None,
        }

    @classmethod
    def _puede_activar_tienda_preview(cls, config: FacturacionQrConfig) -> bool:
        if not config.tipo_documento_id or not config.bodega_id:
            return False
        if not is_pasarela_wompi_lista():
            return False
        return bool(config.forma_pago_id or get_forma_pago_qr())

    @classmethod
    def obtener(cls) -> dict[str, Any]:
        config = cls.get_or_create_config()
        return {
            "message": "Configuración tienda virtual",
            "data": cls.serializar(config),
        }

    @classmethod
    def guardar(  # pylint: disable=too-many-locals,too-many-branches
        cls, user, data: dict[str, Any]
    ) -> dict[str, Any]:
        from ewoa.facturacion_qr.services.facturacion_qr_token_service import (
            FacturacionQrTokenService,
        )

        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Usuario sin empresa",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "message": "No hay empresa en el contexto del usuario",
                            "field": "empresa",
                        }
                    ],
                }
            )

        modo_raw = data.get("modo", ModoPublicacionChoices.DESACTIVADO)
        if modo_raw not in ModoPublicacionChoices.values:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Modo de publicación inválido",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "message": f"Modo no válido: {modo_raw}",
                            "field": "modo",
                        }
                    ],
                }
            )

        campos_opcionales = cls._normalizar_campos_opcionales(
            data.get("campos_opcionales_formulario")
        )
        producto_ids = data.get("producto_ids")
        if producto_ids is not None and not isinstance(producto_ids, list):
            raise FacturacionQrValidationError(
                detail={
                    "message": "producto_ids debe ser una lista",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "field": "producto_ids",
                        }
                    ],
                }
            )

        db_alias = resolve_tenant_db_alias()
        with transaction.atomic(using=db_alias):
            config = cls.get_or_create_config()
            config.modo = modo_raw
            config.todos_los_productos = bool(
                data.get("todos_los_productos", config.todos_los_productos)
            )
            config.campos_opcionales_formulario = campos_opcionales

            tipo_raw = data.get("tipo_documento_id", config.tipo_documento_id)
            if tipo_raw is not None and str(tipo_raw).strip() != "":
                tipo = cls._validar_tipo_documento_venta(int(tipo_raw))
                config.tipo_documento = tipo
            elif modo_raw == ModoPublicacionChoices.TIENDA:
                config.tipo_documento = None

            for fk_field, payload_key in (
                ("forma_pago_id", "forma_pago_id"),
                ("bodega_id", "bodega_id"),
                ("vendedor_id", "vendedor_id"),
                ("domiciliario_id", "domiciliario_id"),
            ):
                if payload_key in data:
                    val = data.get(payload_key)
                    pk = cls._validar_fk_config(fk_field, val) if val else None
                    setattr(config, fk_field, pk)

            if modo_raw == ModoPublicacionChoices.TIENDA:
                cls._validar_modo_tienda(config)
                if not config.forma_pago_id:
                    forma_qr = get_forma_pago_qr()
                    if forma_qr:
                        config.forma_pago = forma_qr

            if modo_raw == ModoPublicacionChoices.CATALOGO:
                if not config.bodega_id:
                    raise FacturacionQrModoTiendaError(
                        message="Debe seleccionar la bodega para mostrar precios/stock",
                        solution="Asigne la bodega en la configuración",
                        field="bodega",
                    )

            config.save()
            cls._sync_productos_publicados(config, producto_ids)

            if config.modo == ModoPublicacionChoices.DESACTIVADO:
                FacturacionQrTokenService.deactivate_for_empresa(int(empresa_id))
            else:
                FacturacionQrTokenService.ensure_token_for_empresa(
                    empresa_id=int(empresa_id), activate=True
                )

        return {
            "message": "Configuración guardada",
            "data": cls.serializar(config),
        }
