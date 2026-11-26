"""
Trazabilidad de aperturas del cajón monedero (POS).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.db import transaction

from ewoa.inventory.models.bodega import Bodega
from ewoa.pos.errors.errores_control_diario import PosControlDiarioDatosError
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.monedero_apertura import PosMonederoApertura
from ewoa.pos.services.control_diario_services import validate_permissions_lectura

PERMISSION_VIEW_MONEDERO = "pos.view_posmonederoapertura"

_ORIGENES_VALIDOS = {c[0] for c in PosMonederoApertura.ORIGEN_CHOICES}
_MODOS_VALIDOS = {c[0] for c in PosMonederoApertura.MODO_CHOICES}


def _validate_permissions_consulta(user) -> None:
    if user.has_perm(PERMISSION_VIEW_MONEDERO):
        return
    validate_permissions_lectura(user)


def _resolve_bodega(bodega_id: int | None) -> Bodega | None:
    if bodega_id is None:
        return None
    return Bodega.objects.filter(pk=int(bodega_id), activo=True).first()


def _control_diario_abierto(bodega_id: int | None) -> PosControlDiario | None:
    if not bodega_id:
        return None
    return (
        PosControlDiario.objects.filter(
            bodega_id=bodega_id,
            esta_aperturado=True,
        )
        .order_by("-fecha")
        .first()
    )


def _parse_fecha(value: str | None, campo: str) -> date | None:
    if not value or not str(value).strip():
        return None
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError as exc:
        raise PosControlDiarioDatosError(
            mensaje=f"Fecha inválida en {campo}.",
            campo=campo,
            solucion="Use formato YYYY-MM-DD.",
        ) from exc


def _to_dict(row: PosMonederoApertura) -> dict[str, Any]:
    usuario = row.usuario
    bodega = row.bodega
    return {
        "id": row.id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "origen": row.origen,
        "origen_display": row.get_origen_display(),
        "modo_envio": row.modo_envio,
        "modo_envio_display": row.get_modo_envio_display(),
        "enviado": row.enviado,
        "motivo": row.motivo or None,
        "impresora_id": row.impresora_id,
        "monedero_pin": row.monedero_pin,
        "print_job_id": row.print_job_id or None,
        "detalle": row.detalle or {},
        "usuario_id": usuario.id if usuario else None,
        "usuario_nombre": (
            usuario.get_full_name() or usuario.username if usuario else None
        ),
        "bodega_id": bodega.id if bodega else None,
        "bodega_descripcion": bodega.descripcion if bodega else None,
        "control_diario_id": row.control_diario_id,
    }


class MonederoAperturaService:
    @staticmethod
    @transaction.atomic
    def registrar(
        user,
        *,
        bodega_id: int | None,
        origen: str,
        enviado: bool,
        motivo: str = "",
        modo_envio: str = PosMonederoApertura.MODO_PULSO,
        impresora_id: int | None = None,
        monedero_pin: int | None = None,
        print_job_id: str | int | None = None,
        detalle: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        validate_permissions_lectura(user)
        if origen not in _ORIGENES_VALIDOS:
            raise PosControlDiarioDatosError(
                mensaje="Origen de apertura no válido.",
                campo="origen",
                solucion=f"Use uno de: {', '.join(sorted(_ORIGENES_VALIDOS))}.",
            )
        if modo_envio not in _MODOS_VALIDOS:
            raise PosControlDiarioDatosError(
                mensaje="Modo de envío no válido.",
                campo="modo_envio",
                solucion=f"Use uno de: {', '.join(sorted(_MODOS_VALIDOS))}.",
            )

        bodega = _resolve_bodega(bodega_id)
        control = _control_diario_abierto(bodega.id if bodega else None)
        job_id = ""
        if print_job_id is not None and str(print_job_id).strip():
            job_id = str(print_job_id).strip()[:64]

        row = PosMonederoApertura.objects.create(
            usuario=user if getattr(user, "is_authenticated", False) else None,
            bodega=bodega,
            control_diario=control,
            origen=origen,
            modo_envio=modo_envio,
            enviado=bool(enviado),
            motivo=(motivo or "")[:64],
            impresora_id=int(impresora_id) if impresora_id else None,
            monedero_pin=int(monedero_pin) if monedero_pin is not None else None,
            print_job_id=job_id,
            detalle=detalle if isinstance(detalle, dict) else {},
        )
        return _to_dict(row)

    @staticmethod
    def listar(
        user,
        *,
        fecha_desde: str | None = None,
        fecha_hasta: str | None = None,
        bodega_id: int | None = None,
        origen: str | None = None,
        limite: int = 100,
    ) -> list[dict[str, Any]]:
        _validate_permissions_consulta(user)

        fd = _parse_fecha(fecha_desde, "fecha_desde")
        fh = _parse_fecha(fecha_hasta, "fecha_hasta")
        if fd and fh and fd > fh:
            raise PosControlDiarioDatosError(
                mensaje="fecha_desde no puede ser posterior a fecha_hasta.",
                campo="fecha_desde",
                solucion="Ajuste el rango de fechas.",
            )

        qs = PosMonederoApertura.objects.select_related(
            "usuario", "bodega", "control_diario"
        )
        if fd:
            qs = qs.filter(created_at__date__gte=fd)
        if fh:
            qs = qs.filter(created_at__date__lte=fh)
        if bodega_id is not None and str(bodega_id).strip():
            qs = qs.filter(bodega_id=int(bodega_id))
        if origen:
            if origen not in _ORIGENES_VALIDOS:
                raise PosControlDiarioDatosError(
                    mensaje="Origen no válido.",
                    campo="origen",
                    solucion=f"Use uno de: {', '.join(sorted(_ORIGENES_VALIDOS))}.",
                )
            qs = qs.filter(origen=origen)

        limite = max(1, min(int(limite or 100), 500))
        return [_to_dict(r) for r in qs[:limite]]

    @classmethod
    def generar_pdf(cls, user, request, **filtros):
        from io import BytesIO

        from django.http import FileResponse
        from django.template.loader import render_to_string
        from django.utils import timezone
        from weasyprint import HTML

        from ewoa.inventory.services.documento_impresion_service import (
            DocumentoImpresionService,
        )

        filas = cls.listar(user, **filtros)
        html = render_to_string(
            "pdf_templates/monedero_aperturas.html",
            {
                "titulo_informe": "Aperturas del monedero",
                "empresa": DocumentoImpresionService.get_datos_empresa(request),
                "logo_base64": DocumentoImpresionService.get_logo(request),
                "fecha_generacion": timezone.localtime(timezone.now()),
                "filas": filas,
            },
        )
        pdf_bytes = HTML(string=html).write_pdf()
        response = FileResponse(
            BytesIO(pdf_bytes),
            content_type="application/pdf",
        )
        response["Content-Disposition"] = (
            'inline; filename="aperturas_monedero.pdf"'
        )
        return response
