"""
Exportación Excel/PDF — facturación masiva (estándar ERP).
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.utils.translation import gettext as _
from rest_framework.request import Request

from ewoa.core.utils.exporter_excel_pdf import (
    ExportarColumnaProp,
    convertir_mes_a_nombre,
    exportar_listado_dict_desde_request,
)
from ewoa.inventory.errors.errores_facturacion_masiva import (
    FacturacionMasivaNotFoundError,
)
from ewoa.inventory.models.facturacion_masiva import (
    EstadoFacturacionMasivaDetalle,
    FacturacionMasivaEjecucion,
    FacturacionMasivaEjecucionDetalle,
)
from ewoa.inventory.services.facturacion_masiva_ejecucion_service import (
    FacturacionMasivaEjecucionService,
    _validar_generar,
)


def _columna(llave: str, titulo: str, ancho: int, **extra) -> ExportarColumnaProp:
    return ExportarColumnaProp(
        llave=llave,
        titulo=titulo,
        ancho_porcentaje=ancho,
        **extra,
    )


def _numero(llave: str, titulo: str, ancho: int) -> ExportarColumnaProp:
    return _columna(llave, titulo, ancho, es_numero_formateado=True)


def _usuarios_por_id(ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    User = get_user_model()
    return {
        u.id: getattr(u, "username", str(u.id)) for u in User.objects.filter(pk__in=ids)
    }


def _periodo_texto(anio: int, mes: int) -> str:
    return f"{convertir_mes_a_nombre(mes)} {anio}"


class FacturacionMasivaExportService:
    @classmethod
    def exportar_historial(cls, request: Request, formato: str):
        user = request.user
        _validar_generar(user)
        qs = FacturacionMasivaEjecucion.objects.all().order_by("-creado_en", "-id")
        anio = request.query_params.get("anio")
        estado = request.query_params.get("estado")
        if anio:
            qs = qs.filter(anio=int(anio))
        if estado:
            qs = qs.filter(estado=estado)
        ejecuciones = list(qs[:500])
        usuarios = _usuarios_por_id({e.usuario_id for e in ejecuciones})

        columnas = [
            _columna("numero", "#", 6),
            _columna("fecha_ejecucion", _("Fecha ejecución"), 16),
            _columna("periodo", _("Periodo"), 12),
            _columna("usuario", _("Usuario"), 14),
            _columna("documentos", _("Documentos"), 12),
            _numero("valor_facturado", _("Valor facturado"), 14),
            _columna("incidencias", _("Incidencias"), 10),
            _columna("estado", _("Estado"), 18),
        ]
        filas: list[dict[str, Any]] = []
        for ej in ejecuciones:
            filas.append(
                {
                    "numero": ej.id,
                    "fecha_ejecucion": (
                        ej.creado_en.strftime("%d/%m/%Y %H:%M") if ej.creado_en else ""
                    ),
                    "periodo": _periodo_texto(ej.anio, ej.mes),
                    "usuario": usuarios.get(ej.usuario_id, str(ej.usuario_id)),
                    "documentos": f"{ej.exitos} / {ej.total_terceros}",
                    "valor_facturado": ej.valor_facturado,
                    "incidencias": ej.incidencias,
                    "estado": ej.get_estado_display(),
                }
            )
        header = _("Historial de ejecuciones")
        filename = "historial_facturacion_masiva"
        return exportar_listado_dict_desde_request(
            request, formato, str(header), filename, columnas, filas
        )

    @classmethod
    def exportar_detalle(cls, request: Request, ejecucion_id: int, formato: str):
        FacturacionMasivaEjecucionService.obtener_ejecucion(
            request.user, ejecucion_id
        )
        try:
            ej = FacturacionMasivaEjecucion.objects.select_related(
                "tipo_documento"
            ).get(pk=ejecucion_id)
        except FacturacionMasivaEjecucion.DoesNotExist as exc:
            raise FacturacionMasivaNotFoundError() from exc

        columnas = [
            _columna("tercero", _("Tercero"), 22),
            _columna("identificacion", _("Identificación"), 14),
            _columna("estado", _("Estado"), 12),
            _numero("valor_factura", _("Valor factura"), 14),
            _columna("documento", _("Documento"), 14),
            _columna("detalle", _("Detalle"), 24),
        ]
        filas: list[dict[str, Any]] = []
        qs = FacturacionMasivaEjecucionDetalle.objects.filter(
            ejecucion_id=ejecucion_id
        ).select_related("tercero", "documento")
        for d in qs.order_by("id"):
            doc_ref = ""
            if d.documento_id and d.documento:
                doc_ref = f"{d.documento.prefijo}-{d.documento.numero_documento}"
            estado_label = dict(EstadoFacturacionMasivaDetalle.choices).get(
                d.estado, d.estado
            )
            filas.append(
                {
                    "tercero": d.tercero.descripcion,
                    "identificacion": d.tercero.identificacion,
                    "estado": estado_label,
                    "valor_factura": d.valor_factura or 0,
                    "documento": doc_ref,
                    "detalle": d.detalle,
                }
            )

        periodo = _periodo_texto(ej.anio, ej.mes)
        header = _("Ejecución #%(id)s — %(periodo)s — %(tipo)s") % {
            "id": ej.id,
            "periodo": periodo,
            "tipo": ej.tipo_documento.descripcion if ej.tipo_documento_id else "",
        }
        filename = f"facturacion_masiva_ejecucion_{ej.id}"
        return exportar_listado_dict_desde_request(
            request, formato, str(header), filename, columnas, filas
        )
