"""
Configuración — facturación masiva (parámetros y terceros).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from django.contrib.auth.models import AbstractUser
from django.db.models import Prefetch
from django.utils.translation import gettext as _

from ewoa.common.models.tercero import Tercero
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.facturacion_masiva_keys import (
    CONFIG_USAR_FACTURACION_MASIVA,
    PERMISO_GESTIONAR,
)
from ewoa.inventory.errors.errores_facturacion_masiva import (
    FacturacionMasivaError,
    FacturacionMasivaModuloInactivoError,
    FacturacionMasivaNotFoundError,
    FacturacionMasivaPermissionError,
)
from ewoa.inventory.models.facturacion_masiva import (
    FacturacionMasivaParametro,
    FacturacionMasivaTerceroConfig,
    FacturacionMasivaTerceroProducto,
)
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.facturacion_masiva_helpers import (
    datos_tooltip_linea_venta,
    detalle_tipo_documento_dict,
    estimar_total_linea_venta,
    normalizar_detalle_producto_config,
    q_filtro_buscar_tercero,
    resumen_impuestos_producto,
    resolver_cantidad_producto,
    resolver_precio_venta_producto,
    validar_cantidad_config,
    validar_requisitos_tipo_masiva,
)

_PRODUCTO_TARIFAS_REL = (
    "producto__tarifa_iva",
    "producto__tarifa_inc",
    "producto__tarifa_ibua",
    "producto__tipo_impuesto_licor",
)


def _config_a_dict(
    cfg: FacturacionMasivaTerceroConfig,
    tipo_documento: TipoDocumento | None = None,
) -> dict[str, Any]:
    valor_est = Decimal("0")
    productos = []
    for lp in cfg.productos.all():
        if not lp.producto.activo:
            continue
        cant = resolver_cantidad_producto(lp.cantidad)
        precio = resolver_precio_venta_producto(lp.producto, lp.precio_unitario)
        desc_pct = lp.descuento_porcentaje
        desc_val = lp.descuento_valor
        valor_est += estimar_total_linea_venta(
            lp.producto,
            cant,
            precio,
            tipo_documento,
            descuento_porcentaje=desc_pct,
            descuento_valor=desc_val,
        )
        productos.append(
            {
                "id": lp.id,
                "producto_id": lp.producto_id,
                "producto_descripcion": lp.producto.descripcion,
                "cantidad": str(lp.cantidad) if lp.cantidad else None,
                "precio_unitario": (
                    str(lp.precio_unitario) if lp.precio_unitario else None
                ),
                "descuento_porcentaje": (
                    str(lp.descuento_porcentaje) if lp.descuento_porcentaje else None
                ),
                "descuento_valor": (
                    str(lp.descuento_valor) if lp.descuento_valor else None
                ),
                "observacion": lp.observacion or "",
                "impuestos_resumen": resumen_impuestos_producto(lp.producto),
                "impuestos_tooltip": datos_tooltip_linea_venta(
                    lp.producto,
                    cant,
                    precio,
                    tipo_documento,
                    descuento_porcentaje=desc_pct,
                    descuento_valor=desc_val,
                ),
                "orden": lp.orden,
            }
        )
    t = cfg.tercero
    return {
        "id": cfg.id,
        "tercero_id": t.id,
        "tercero_nombre": t.descripcion,
        "identificacion": t.identificacion,
        "activo": cfg.activo,
        "valor_estimado": str(valor_est.quantize(Decimal("0.01"))),
        "productos": productos,
    }


class FacturacionMasivaConfigService:
    @classmethod
    def validar_gestion(cls, user: AbstractUser) -> None:
        cls._validar_gestion(user)

    @classmethod
    def _validar_gestion(cls, user: AbstractUser) -> None:
        if not user.has_perm(PERMISO_GESTIONAR):
            raise FacturacionMasivaPermissionError(action=_("gestionar"))
        if not ConfiguracionGeneral.get_bool(CONFIG_USAR_FACTURACION_MASIVA):
            raise FacturacionMasivaModuloInactivoError()

    @classmethod
    def modulo_activo(cls) -> bool:
        return ConfiguracionGeneral.get_bool(CONFIG_USAR_FACTURACION_MASIVA)

    @classmethod
    def _parametros(cls) -> FacturacionMasivaParametro:
        obj, _created = FacturacionMasivaParametro.objects.get_or_create(pk=1)
        return obj

    @classmethod
    def _tipo_documento_masiva(cls) -> TipoDocumento | None:
        param = (
            FacturacionMasivaParametro.objects.select_related("tipo_documento")
            .filter(pk=1)
            .first()
        )
        if param is None:
            param, _created = FacturacionMasivaParametro.objects.get_or_create(pk=1)
        if not param.tipo_documento_id:
            return None
        if getattr(param, "tipo_documento", None):
            return param.tipo_documento
        return TipoDocumento.objects.filter(pk=param.tipo_documento_id).first()

    @classmethod
    def obtener_parametros(cls, user: AbstractUser) -> dict[str, Any]:
        cls._validar_gestion(user)
        p = cls._parametros()
        tipo = cls._tipo_documento_masiva()
        return {
            "usar_facturacion_masiva": cls.modulo_activo(),
            "tipo_documento_id": p.tipo_documento_id,
            "prefijo": p.prefijo or "",
            "observacion_predeterminada": p.observacion_predeterminada or "",
            "tipo_documento_detalle": detalle_tipo_documento_dict(tipo),
        }

    @classmethod
    @atomic_tenant
    def guardar_parametros(cls, user: AbstractUser, data: dict[str, Any]) -> dict:
        cls._validar_gestion(user)
        if "usar_facturacion_masiva" in data:
            ConfiguracionGeneral.objects.update_or_create(
                configuracion=CONFIG_USAR_FACTURACION_MASIVA,
                defaults={"valor_booleano": bool(data["usar_facturacion_masiva"])},
            )
        p = cls._parametros()
        campos = []
        if "tipo_documento_id" in data:
            try:
                tipo = TipoDocumento.objects.get(
                    pk=int(data["tipo_documento_id"]), activo=True
                )
            except (TipoDocumento.DoesNotExist, TypeError, ValueError) as exc:
                raise FacturacionMasivaError(
                    message=_("El tipo de documento está inactivo."),
                    field="tipo_documento_id",
                    code="FMAS_020",
                ) from exc
            validar_requisitos_tipo_masiva(tipo)
            p.tipo_documento_id = tipo.id
            campos.append("tipo_documento_id")
        if "prefijo" in data:
            p.prefijo = (data.get("prefijo") or "").strip()
            campos.append("prefijo")
        if "observacion_predeterminada" in data:
            p.observacion_predeterminada = data.get("observacion_predeterminada") or ""
            campos.append("observacion_predeterminada")
        if campos:
            p.save(update_fields=campos)
        return cls.obtener_parametros(user)

    @classmethod
    def listar_terceros_config(
        cls,
        user: AbstractUser,
        *,
        activo: Optional[bool] = True,
        buscar: str = "",
    ) -> list[dict[str, Any]]:
        cls._validar_gestion(user)
        tipo_doc = cls._tipo_documento_masiva()
        qs = FacturacionMasivaTerceroConfig.objects.select_related(
            "tercero"
        ).prefetch_related(
            Prefetch(
                "productos",
                queryset=FacturacionMasivaTerceroProducto.objects.select_related(
                    *_PRODUCTO_TARIFAS_REL
                ),
            )
        )
        if activo is not None:
            qs = qs.filter(activo=activo, tercero__activo=True)
        texto = (buscar or "").strip()
        if texto:
            qs = qs.filter(q_filtro_buscar_tercero(texto))
        resultado: list[dict[str, Any]] = []
        for cfg in qs.order_by("tercero__descripcion", "id"):
            resultado.append(_config_a_dict(cfg, tipo_doc))
        return resultado

    @classmethod
    @atomic_tenant
    def guardar_tercero_config(
        cls,
        user: AbstractUser,
        *,
        tercero_id: int,
        activo: bool = True,
        productos: list[dict[str, Any]],
    ) -> dict[str, Any]:
        cls._validar_gestion(user)
        try:
            tercero = Tercero.objects.get(pk=tercero_id, activo=True)
        except Tercero.DoesNotExist as exc:
            raise FacturacionMasivaError(
                message=_("El tercero no existe o está inactivo."),
                field="tercero_id",
                code="FMAS_010",
            ) from exc
        cfg, _created_cfg = FacturacionMasivaTerceroConfig.objects.get_or_create(
            tercero=tercero,
            defaults={"activo": activo},
        )
        cfg.activo = activo
        cfg.save(update_fields=["activo", "actualizado_en"])
        cfg.productos.all().delete()
        tipo_doc = cls._tipo_documento_masiva()
        vistos: set[int] = set()
        for idx, row in enumerate(productos):
            pid = row.get("producto_id")
            if not pid:
                continue
            pid_int = int(pid)
            if pid_int in vistos:
                raise FacturacionMasivaError(
                    message=_("Producto duplicado en la lista del tercero."),
                    field="productos",
                    code="FMAS_033",
                )
            vistos.add(pid_int)
            validar_cantidad_config(row.get("cantidad"))
            desc_pct, desc_val, obs = normalizar_detalle_producto_config(
                row, tipo_doc
            )
            if not Producto.objects.filter(pk=pid_int, activo=True).exists():
                raise FacturacionMasivaError(
                    message=_("Producto inactivo o inexistente."),
                    field="productos",
                    code="FMAS_011",
                )
            FacturacionMasivaTerceroProducto.objects.create(
                config=cfg,
                producto_id=pid_int,
                cantidad=row.get("cantidad"),
                precio_unitario=row.get("precio_unitario"),
                descuento_porcentaje=desc_pct,
                descuento_valor=desc_val,
                observacion=(obs or "").strip(),
                orden=row.get("orden", idx),
            )
        cfg = (
            FacturacionMasivaTerceroConfig.objects.select_related("tercero")
            .prefetch_related(
                Prefetch(
                    "productos",
                    queryset=FacturacionMasivaTerceroProducto.objects.select_related(
                        *_PRODUCTO_TARIFAS_REL
                    ),
                )
            )
            .get(pk=cfg.pk)
        )
        return _config_a_dict(cfg, cls._tipo_documento_masiva())

    @classmethod
    @atomic_tenant
    def copiar_config(
        cls,
        user: AbstractUser,
        *,
        origen_config_id: int,
        destino_tercero_id: int,
    ) -> dict[str, Any]:
        cls._validar_gestion(user)
        try:
            origen = FacturacionMasivaTerceroConfig.objects.prefetch_related(
                "productos"
            ).get(pk=origen_config_id)
        except FacturacionMasivaTerceroConfig.DoesNotExist as exc:
            raise FacturacionMasivaNotFoundError() from exc
        productos = [
            {
                "producto_id": p.producto_id,
                "cantidad": p.cantidad,
                "precio_unitario": p.precio_unitario,
                "descuento_porcentaje": p.descuento_porcentaje,
                "descuento_valor": p.descuento_valor,
                "observacion": p.observacion,
                "orden": p.orden,
            }
            for p in origen.productos.all()
        ]
        return cls.guardar_tercero_config(
            user,
            tercero_id=destino_tercero_id,
            activo=origen.activo,
            productos=productos,
        )

    @classmethod
    @atomic_tenant
    def eliminar_masivo(cls, user: AbstractUser, config_ids: list[int]) -> dict:
        cls._validar_gestion(user)
        qs = FacturacionMasivaTerceroConfig.objects.filter(pk__in=config_ids)
        eliminados = qs.count()
        qs.delete()
        return {"eliminados": eliminados}

    @classmethod
    @atomic_tenant
    def actualizar_activo_masivo(
        cls,
        user: AbstractUser,
        *,
        config_ids: list[int],
        activo: bool,
    ) -> dict:
        cls._validar_gestion(user)
        actualizados = FacturacionMasivaTerceroConfig.objects.filter(
            pk__in=config_ids
        ).update(activo=activo)
        return {"actualizados": actualizados}

    @classmethod
    @atomic_tenant
    def agregar_producto_masivo(  # pylint: disable=too-many-arguments
        cls,
        user: AbstractUser,
        *,
        config_ids: list[int],
        producto_id: int,
        cantidad=None,
        precio_unitario=None,
    ) -> dict:
        cls._validar_gestion(user)
        if not Producto.objects.filter(pk=producto_id, activo=True).exists():
            raise FacturacionMasivaError(
                message=_("Producto inactivo o inexistente."),
                field="producto_id",
                code="FMAS_011",
            )
        validar_cantidad_config(cantidad)
        configs = FacturacionMasivaTerceroConfig.objects.filter(pk__in=config_ids)
        agregados = 0
        actualizados = 0
        for cfg in configs:
            linea, created = FacturacionMasivaTerceroProducto.objects.get_or_create(
                config=cfg,
                producto_id=producto_id,
                defaults={
                    "cantidad": cantidad,
                    "precio_unitario": precio_unitario,
                    "descuento_porcentaje": None,
                    "descuento_valor": None,
                    "observacion": "",
                    "orden": cfg.productos.count(),
                },
            )
            if created:
                agregados += 1
                continue
            campos = []
            if cantidad is not None:
                linea.cantidad = cantidad
                campos.append("cantidad")
            if precio_unitario is not None:
                linea.precio_unitario = precio_unitario
                campos.append("precio_unitario")
            if campos:
                linea.save(update_fields=campos)
                actualizados += 1
        return {"agregados": agregados, "actualizados": actualizados}
