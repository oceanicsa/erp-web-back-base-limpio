"""
Asignación de impresora PrintNode por bodega (monedero / cajón).
"""

from __future__ import annotations

from typing import Any

from django.db import transaction

from ewoa.inventory.models.bodega import Bodega
from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion
from ewoa.pos.models.monedero_apertura import PosMonederoApertura
from ewoa.pos.services.control_diario_services import validate_permissions_lectura
from ewoa.pos.services.escpos_cash_drawer import (
    build_escpos_cash_drawer_kick_bytes,
    normalize_monedero_pin,
)
from ewoa.pos.services.monedero_apertura_services import MonederoAperturaService
from ewoa.pos.services.pos_printnode_bodega import resolver_impresora_bodega
from ewoa.pos.services.pos_impresion_transport import send_pos_raw_ticket


def _validate_permissions_configuracion(user) -> None:
    if user.has_perm("inventory.view_bodega"):
        return
    from ewoa.pos.errors.errores_control_diario import PosControlDiarioPermissionError

    raise PosControlDiarioPermissionError(es_apertura=False)


def _validate_permissions_actualizar(user) -> None:
    if user.has_perm("inventory.change_bodega"):
        return
    from ewoa.pos.errors.errores_control_diario import PosControlDiarioPermissionError

    raise PosControlDiarioPermissionError(es_apertura=False)


def _get_or_create_config(bodega: Bodega) -> PosBodegaConfiguracion:
    config, _ = PosBodegaConfiguracion.objects.get_or_create(bodega=bodega)
    return config


class BodegaImpresoraService:
    @staticmethod
    def listar_asignaciones(user) -> list[dict[str, Any]]:
        _validate_permissions_configuracion(user)
        bodegas = Bodega.objects.filter(activo=True).order_by("descripcion")
        resultado: list[dict[str, Any]] = []
        for bodega in bodegas:
            config = PosBodegaConfiguracion.objects.filter(bodega=bodega).first()
            resultado.append(
                {
                    "bodega_id": bodega.id,
                    "bodega_descripcion": bodega.descripcion,
                    "bodega_prefijo": bodega.prefijo,
                    "impresora_id": config.impresora_id if config else None,
                    "nombre_impresora": (config.nombre_impresora if config else None),
                    "monedero_pin": (
                        normalize_monedero_pin(config.monedero_pin) if config else 0
                    ),
                    "impresora_disponible": resolver_impresora_bodega(bodega.id)
                    is not None,
                }
            )
        return resultado

    @staticmethod
    @transaction.atomic
    def guardar_asignaciones(
        user, asignaciones: list[dict[str, Any]]
    ) -> dict[str, Any]:
        _validate_permissions_actualizar(user)
        actualizadas = 0
        for item in asignaciones:
            bodega_id = item.get("bodega_id")
            if bodega_id is None:
                continue
            bodega = Bodega.objects.filter(pk=int(bodega_id), activo=True).first()
            if not bodega:
                continue
            config = _get_or_create_config(bodega)
            impresora_id = item.get("impresora_id")
            if impresora_id is not None and int(impresora_id) <= 0:
                impresora_id = None
            config.impresora_id = int(impresora_id) if impresora_id else None
            nombre = item.get("nombre_impresora")
            config.nombre_impresora = (
                str(nombre).strip() if nombre and str(nombre).strip() else None
            )
            if config.impresora_id:
                config.monedero_pin = normalize_monedero_pin(item.get("monedero_pin"))
            else:
                config.monedero_pin = 0
            config.save(
                update_fields=[
                    "impresora_id",
                    "nombre_impresora",
                    "monedero_pin",
                    "updated_at",
                ]
            )
            actualizadas += 1
        return {"actualizadas": actualizadas}

    @staticmethod
    def abrir_monedero(
        user,
        *,
        bodega_id: int | None = None,
        origen: str = PosMonederoApertura.ORIGEN_APERTURA_DIA,
    ) -> dict[str, Any]:
        """
        Envía pulso ESC/POS al cajón vía PrintNode y registra trazabilidad.
        `bodega_id` opcional (p. ej. bodega activa en POS); si no, usa la del usuario.
        """
        validate_permissions_lectura(user)
        resolved_bodega_id = (
            bodega_id if bodega_id is not None else getattr(user, "bodega_id", None)
        )
        resultado: dict[str, Any] = {
            "enviado": False,
            "motivo": "",
            "message": "",
        }

        if not resolved_bodega_id:
            resultado.update(
                {
                    "motivo": "sin_bodega",
                    "message": "No se indicó bodega y el usuario no tiene bodega asignada.",
                }
            )
            MonederoAperturaService.registrar(
                user,
                bodega_id=None,
                origen=origen,
                enviado=False,
                motivo="sin_bodega",
                modo_envio=PosMonederoApertura.MODO_PULSO,
            )
            return resultado

        config = PosBodegaConfiguracion.objects.filter(
            bodega_id=resolved_bodega_id
        ).first()
        if not config or not config.impresora_id:
            resultado.update(
                {
                    "motivo": "sin_impresora",
                    "message": "La bodega no tiene impresora de monedero configurada.",
                }
            )
            MonederoAperturaService.registrar(
                user,
                bodega_id=int(resolved_bodega_id),
                origen=origen,
                enviado=False,
                motivo="sin_impresora",
                modo_envio=PosMonederoApertura.MODO_PULSO,
            )
            return resultado

        pin = normalize_monedero_pin(config.monedero_pin)
        printer_id = int(config.impresora_id)
        try:
            ticket = build_escpos_cash_drawer_kick_bytes(pin=pin)
            job_id = send_pos_raw_ticket(
                user,
                printer_id,
                ticket,
                title="Apertura monedero — ERP",
            )
            resultado.update(
                {
                    "enviado": True,
                    "motivo": "ok",
                    "printer_id": printer_id,
                    "monedero_pin": pin,
                    "print_job_id": job_id,
                    "message": "Comando de apertura de monedero enviado.",
                }
            )
            traza = MonederoAperturaService.registrar(
                user,
                bodega_id=int(resolved_bodega_id),
                origen=origen,
                enviado=True,
                motivo="ok",
                modo_envio=PosMonederoApertura.MODO_PULSO,
                impresora_id=printer_id,
                monedero_pin=pin,
                print_job_id=job_id,
            )
            resultado["trazabilidad_id"] = traza.get("id")
            return resultado
        except (ValueError, RuntimeError) as exc:
            MonederoAperturaService.registrar(
                user,
                bodega_id=int(resolved_bodega_id),
                origen=origen,
                enviado=False,
                motivo="error_impresion",
                modo_envio=PosMonederoApertura.MODO_PULSO,
                impresora_id=printer_id,
                monedero_pin=pin,
                detalle={"error": str(exc)},
            )
            raise
