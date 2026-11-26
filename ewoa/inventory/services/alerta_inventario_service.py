"""
Evaluación de alertas de stock crítico según configuración global de la empresa.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db import transaction

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.models.alerta_inventario import AlertaInventarioEstado
from ewoa.inventory.models.productos import Producto


@dataclass(frozen=True)
class AlertaInventarioConfig:
    activa: bool
    umbral: int
    limite_avisos: int


class AlertaInventarioService:
    @classmethod
    def obtener_config(cls) -> AlertaInventarioConfig:
        return AlertaInventarioConfig(
            activa=ConfiguracionGeneral.alerta_inventario_activa(),
            umbral=ConfiguracionGeneral.alerta_inventario_umbral(),
            limite_avisos=ConfiguracionGeneral.alerta_inventario_limite_avisos(),
        )

    @classmethod
    def respuesta_inactiva(cls) -> dict[str, Any]:
        return {
            "activa": False,
            "umbral": 0,
            "limite_avisos": 1,
            "hay_alertas": False,
            "productos_bajo_umbral": [],
            "alertas_nuevas": [],
        }

    @classmethod
    def es_bajo_umbral(cls, saldo: float | None, umbral: int) -> bool:
        if saldo is None:
            return False
        return float(saldo) <= float(umbral)

    @classmethod
    def _producto_info(cls, producto: Producto, saldo: float) -> dict[str, Any]:
        return {
            "id": producto.id,
            "codigo": producto.codigo or "",
            "descripcion": producto.descripcion or "",
            "saldo": float(saldo),
        }

    @classmethod
    def _resolver_bodega_usuario_id(cls, user) -> int | None:
        bodega_id = getattr(user, "bodega_id", None)
        if bodega_id is None:
            return None
        try:
            bodega_id = int(bodega_id)
        except (TypeError, ValueError):
            return None
        return bodega_id if bodega_id > 0 else None

    @classmethod
    def _actualizar_estado(
        cls,
        *,
        producto_id: int,
        bajo_umbral: bool,
        config: AlertaInventarioConfig,
        estados: dict[int, AlertaInventarioEstado],
    ) -> bool:
        estado = estados.get(producto_id)
        if estado is None:
            estado = AlertaInventarioEstado(producto_id=producto_id)
            estados[producto_id] = estado

        if not bajo_umbral:
            if estado.estaba_bajo_umbral:
                estado.estaba_bajo_umbral = False
                estado.save()
            return False

        if estado.estaba_bajo_umbral:
            return False

        notificar = estado.contador_avisos < config.limite_avisos
        if notificar:
            estado.contador_avisos += 1
        estado.estaba_bajo_umbral = True
        estado.save()
        return notificar

    @classmethod
    def enriquecer_listado(cls, user, resultados: list[dict[str, Any]]) -> None:
        for row in resultados:
            row["bajo_umbral"] = False

        config = cls.obtener_config()
        if not config.activa:
            return

        bodega_usuario_id = cls._resolver_bodega_usuario_id(user)
        if bodega_usuario_id is None:
            return

        for row in resultados:
            if not row.get("activo", True):
                continue
            if not row.get("maneja_existencias", True):
                continue
            saldo = row.get("saldo_bodega_usuario")
            if saldo is None:
                continue
            row["bajo_umbral"] = cls.es_bajo_umbral(float(saldo), config.umbral)

    @classmethod
    @transaction.atomic
    def evaluar_dashboard(cls, user) -> dict[str, Any]:
        config = cls.obtener_config()
        if not config.activa:
            return cls.respuesta_inactiva()

        bodega_usuario_id = cls._resolver_bodega_usuario_id(user)
        base = {
            "activa": True,
            "umbral": config.umbral,
            "limite_avisos": config.limite_avisos,
            "hay_alertas": False,
            "productos_bajo_umbral": [],
            "alertas_nuevas": [],
        }
        if bodega_usuario_id is None:
            return base

        productos = list(
            Producto.objects.filter(activo=True, maneja_existencias=True).only(
                "id", "codigo", "descripcion"
            )
        )
        if not productos:
            return base

        producto_ids = [producto.id for producto in productos]
        estados = {
            estado.producto_id: estado
            for estado in AlertaInventarioEstado.objects.filter(
                producto_id__in=producto_ids
            )
        }

        productos_bajo_umbral: list[dict[str, Any]] = []
        alertas_nuevas: list[dict[str, Any]] = []

        from ewoa.inventory.services.producto_saldo_listado_service import (
            ProductoSaldoListadoService,
        )

        for producto in productos:
            saldo = ProductoSaldoListadoService._calcular_saldo(
                producto.id, bodega_usuario_id
            )
            bajo_umbral = cls.es_bajo_umbral(saldo, config.umbral)
            info = cls._producto_info(producto, saldo)

            if bajo_umbral:
                productos_bajo_umbral.append(info)

            if cls._actualizar_estado(
                producto_id=producto.id,
                bajo_umbral=bajo_umbral,
                config=config,
                estados=estados,
            ):
                alertas_nuevas.append(info)

        base["productos_bajo_umbral"] = productos_bajo_umbral
        base["alertas_nuevas"] = alertas_nuevas
        base["hay_alertas"] = len(productos_bajo_umbral) > 0
        return base
