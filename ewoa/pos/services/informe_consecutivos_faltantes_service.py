"""
Informe tirilla POS: consecutivos faltantes en FV por rango de fechas y bodega.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from io import BytesIO
from math import ceil
from typing import Any, Dict, Optional, Tuple

from django.db.models import Exists, OuterRef
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoEdicionChoices,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_informe_consecutivos_faltantes import (
    InformeConsecutivosFaltantesValidationError,
)
from ewoa.pos.utils.documento_fmt import numero_documento_prefijo_guion
from ewoa.pos.utils.fecha_operativa import q_fecha_operativa_documento_rango
from ewoa.pos.utils.informe_tipos_documento import (
    q_filtro_tipo_documento_fv_informe,
    tipos_doc_desde_peticion,
)
from ewoa.utils.date_utils import safe_parse_date

# Huecos con más faltantes se muestran en una sola fila (rango + cantidad).
MAX_HUECO_DETALLADO = 50
# Límite de filas tras resumir huecos (muchos huecos pequeños).
MAX_FILAS_CONSECUTIVOS_FALTANTES = 5000
DEFAULT_LIMITE_FILAS_JSON = 500


@dataclass(frozen=True)
class InformeConsecutivosFaltantesParams:
    fecha_desde: date
    fecha_hasta: date
    bodega_id: int
    tipos_doc: Optional[tuple[int, ...]] = None
    offset: int = 0
    limite: int = DEFAULT_LIMITE_FILAS_JSON


def _fmt_periodo_cabecera(fecha_desde: date, fecha_hasta: date) -> str:
    return f"{fecha_desde:%d/%m/%Y} a {fecha_hasta:%d/%m/%Y}"


def numeros_faltantes_en_secuencia(
    numeros: set[int],
    *,
    max_filas: int | None = None,
) -> list[int]:
    """
    Dado el conjunto de consecutivos ya emitidos en un mismo (tipo, prefijo), devuelve
    los números enteros faltantes entre pares consecutivos ordenados (excluye huecos
    antes del mínimo o después del máximo).
    """
    if not numeros:
        return []
    ordenados = sorted(numeros)
    faltantes: list[int] = []
    for actual, siguiente in zip(ordenados, ordenados[1:]):
        if siguiente - actual <= 1:
            continue
        for n in range(actual + 1, siguiente):
            faltantes.append(n)
            if max_filas is not None and len(faltantes) >= max_filas:
                return faltantes
    return faltantes


def _parse_paginacion_filas(qp) -> tuple[int, int]:
    raw_offset = qp.get("offset")
    offset = 0
    if raw_offset not in (None, "") and str(raw_offset).strip() != "":
        try:
            offset = int(str(raw_offset).strip())
        except (TypeError, ValueError) as exc:
            raise InformeConsecutivosFaltantesValidationError(
                mensaje="El valor de offset debe ser numérico.",
                solucion="Envíe offset >= 0.",
                campo="offset",
                error_code="POSCON_009",
            ) from exc
    if offset < 0:
        raise InformeConsecutivosFaltantesValidationError(
            mensaje="El valor de offset no puede ser negativo.",
            solucion="Envíe offset >= 0.",
            campo="offset",
            error_code="POSCON_009",
        )

    raw_limite = qp.get("limite")
    limite = DEFAULT_LIMITE_FILAS_JSON
    if raw_limite not in (None, "") and str(raw_limite).strip() != "":
        try:
            limite = int(str(raw_limite).strip())
        except (TypeError, ValueError) as exc:
            raise InformeConsecutivosFaltantesValidationError(
                mensaje="El valor de limite debe ser numérico.",
                solucion=(
                    f"Envíe limite entre 1 y {MAX_FILAS_CONSECUTIVOS_FALTANTES}."
                ),
                campo="limite",
                error_code="POSCON_010",
            ) from exc
    if limite < 1 or limite > MAX_FILAS_CONSECUTIVOS_FALTANTES:
        raise InformeConsecutivosFaltantesValidationError(
            mensaje=("El valor de limite está fuera del rango permitido."),
            solucion=(f"Use un limite entre 1 y {MAX_FILAS_CONSECUTIVOS_FALTANTES}."),
            campo="limite",
            error_code="POSCON_010",
        )
    return offset, limite


@dataclass
class _AcumuladorFilasInforme:
    offset: int
    limite: int
    filas: list[dict[str, str]]
    filas_generadas: int = 0

    def agregar_bloque(self, bloque: list[dict[str, str]]) -> None:
        for fila in bloque:
            idx = self.filas_generadas
            self.filas_generadas += 1
            if idx < self.offset:
                continue
            if len(self.filas) < self.limite:
                self.filas.append(fila)

    @property
    def hay_mas_filas(self) -> bool:
        return self.filas_generadas > self.offset + len(self.filas)


def filas_consecutivos_faltantes_grupo(
    numeros: set[int],
    *,
    codigo: str,
    prefijo_fmt: str,
) -> tuple[list[dict[str, str]], int]:
    """
    Filas para el informe y total real de consecutivos faltantes.
    """
    if not numeros:
        return [], 0
    ordenados = sorted(numeros)
    filas: list[dict[str, str]] = []
    total_faltantes = 0
    for actual, siguiente in zip(ordenados, ordenados[1:]):
        if siguiente - actual <= 1:
            continue
        desde = actual + 1
        hasta = siguiente - 1
        cantidad = hasta - desde + 1
        total_faltantes += cantidad
        if cantidad <= MAX_HUECO_DETALLADO:
            for n in range(desde, hasta + 1):
                filas.append(
                    {
                        "tipo_codigo": codigo,
                        "numero_fmt": numero_documento_prefijo_guion(prefijo_fmt, n),
                    }
                )
            continue
        fmt_desde = numero_documento_prefijo_guion(prefijo_fmt, desde)
        fmt_hasta = numero_documento_prefijo_guion(prefijo_fmt, hasta)
        filas.append(
            {
                "tipo_codigo": codigo,
                "numero_fmt": f"{fmt_desde} … {fmt_hasta} ({cantidad})",
            }
        )
    return filas, total_faltantes


def _normalizar_prefijo(prefijo: str) -> str:
    return (prefijo or "").strip().upper()


class InformeConsecutivosFaltantesService:
    @classmethod
    def params_desde_query(cls, qp) -> InformeConsecutivosFaltantesParams:
        fecha_unica = qp.get("fecha")
        fi_raw = qp.get("fecha_inicial") or qp.get("fecha_desde") or fecha_unica
        ff_raw = qp.get("fecha_final") or qp.get("fecha_hasta") or fecha_unica
        if not fi_raw or str(fi_raw).strip() == "":
            raise InformeConsecutivosFaltantesValidationError(
                mensaje="El valor de fecha_desde es obligatorio.",
                solucion="Envíe fecha_desde en formato YYYY-MM-DD.",
                campo="fecha_desde",
                error_code="POSCON_002",
            )
        if not ff_raw or str(ff_raw).strip() == "":
            raise InformeConsecutivosFaltantesValidationError(
                mensaje="El valor de fecha_hasta es obligatorio.",
                solucion="Envíe fecha_hasta en formato YYYY-MM-DD.",
                campo="fecha_hasta",
                error_code="POSCON_006",
            )
        try:
            fecha_desde = safe_parse_date(str(fi_raw))
            fecha_hasta = safe_parse_date(str(ff_raw))
        except ValueError as exc:
            raise InformeConsecutivosFaltantesValidationError(
                mensaje="Las fechas no tienen un formato válido.",
                solucion="Use formato YYYY-MM-DD.",
                campo="fecha",
                error_code="POSCON_003",
            ) from exc
        if fecha_hasta < fecha_desde:
            raise InformeConsecutivosFaltantesValidationError(
                mensaje=(
                    "El valor de fecha_hasta no puede ser anterior a fecha_desde."
                ),
                solucion="Ajuste el rango de fechas.",
                campo="fecha_hasta",
                error_code="POSCON_007",
            )

        raw_b = qp.get("bodega") or qp.get("bodega_id")
        if raw_b in (None, "") or str(raw_b).strip() == "":
            raise InformeConsecutivosFaltantesValidationError(
                mensaje="El valor de bodega es obligatorio.",
                solucion="Envíe bodega o bodega_id.",
                campo="bodega",
                error_code="POSCON_004",
            )
        try:
            bodega_id = int(str(raw_b).strip())
        except (TypeError, ValueError) as exc:
            raise InformeConsecutivosFaltantesValidationError(
                mensaje="El valor de bodega debe ser numérico.",
                solucion="Envíe un id de bodega válido.",
                campo="bodega",
                error_code="POSCON_004",
            ) from exc

        offset, limite = _parse_paginacion_filas(qp)

        return InformeConsecutivosFaltantesParams(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            bodega_id=bodega_id,
            tipos_doc=tipos_doc_desde_peticion(qp),
            offset=offset,
            limite=limite,
        )

    @classmethod
    def respuesta_desde_peticion(cls, user: Any, request) -> FileResponse:
        params = cls.params_desde_query(request.query_params)
        return cls.generar_pdf(user, params)

    @classmethod
    def generar_pdf(
        cls, user: Any, params: InformeConsecutivosFaltantesParams
    ) -> FileResponse:
        DocumentoService.validate_permissions(user, "read")
        params_pdf = replace(
            params,
            offset=0,
            limite=MAX_FILAS_CONSECUTIVOS_FALTANTES,
        )
        payload = cls._build_payload(user, params_pdf)
        ctx = cls._contexto_pdf(user, payload, len(payload.get("filas") or []))
        html = render_to_string(
            "pdf_templates/informe_consecutivos_faltantes_pos.html", ctx
        )
        pdf_bytes = HTML(string=html).write_pdf()
        fd = params.fecha_desde
        fh = params.fecha_hasta
        if fd == fh:
            rango = f"{fd:%Y%m%d}"
        else:
            rango = f"{fd:%Y%m%d}_{fh:%Y%m%d}"
        fname = f"consecutivos_faltantes_{rango}_b{params.bodega_id}.pdf"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{fname}"'
        return response

    @classmethod
    def _build_payload(
        cls, user: Any, params: InformeConsecutivosFaltantesParams
    ) -> Dict[str, Any]:
        dummy_r = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy_r)

        bodega = (
            Bodega.objects.filter(pk=params.bodega_id)
            .values("prefijo", "descripcion")
            .first()
        )
        if not bodega:
            raise InformeConsecutivosFaltantesValidationError(
                mensaje="La bodega indicada no existe.",
                solucion="Verifique el id de bodega.",
                campo="bodega",
                error_code="POSCON_005",
            )
        prefijo_bodega = (bodega["prefijo"] or "").strip()

        item_en_bodega = DocumentoItem.objects.filter(
            documento_id=OuterRef("pk"),
            bodega_id=params.bodega_id,
        )
        qs = (
            Documento.objects.filter(
                Exists(item_en_bodega),
                prefijo__iexact=prefijo_bodega,
                anulado=False,
                estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
                tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA
                ),
            )
            .filter(
                q_fecha_operativa_documento_rango(
                    params.fecha_desde,
                    params.fecha_hasta,
                )
            )
            .filter(q_filtro_tipo_documento_fv_informe(params.tipos_doc))
        )

        grupos: Dict[Tuple[int, str], Dict[str, Any]] = defaultdict(
            lambda: {"codigo": "", "numeros": set(), "prefijo_display": ""}
        )

        for tipo_id, codigo_raw, prefijo_raw, numero in qs.values_list(
            "tipo_de_documento_id",
            "tipo_de_documento__codigo",
            "prefijo",
            "numero_documento",
        ).iterator(chunk_size=500):
            pref = _normalizar_prefijo(prefijo_raw)
            key = (tipo_id, pref)
            codigo = (codigo_raw or "").strip() or "—"
            g = grupos[key]
            g["codigo"] = codigo
            g["numeros"].add(numero)
            if not g["prefijo_display"]:
                g["prefijo_display"] = (prefijo_raw or "").strip()

        acum = _AcumuladorFilasInforme(
            offset=params.offset,
            limite=params.limite,
            filas=[],
        )
        total_faltantes = 0
        for (_tipo_id, pref), data in sorted(
            grupos.items(),
            key=lambda kv: (kv[1]["codigo"].lower(), kv[0][1]),
        ):
            numeros = data["numeros"]
            codigo = data["codigo"]
            if len(numeros) == 0:
                continue
            prefijo_fmt = data["prefijo_display"] or pref
            bloque, cuenta = filas_consecutivos_faltantes_grupo(
                numeros,
                codigo=codigo,
                prefijo_fmt=prefijo_fmt,
            )
            total_faltantes += cuenta
            acum.agregar_bloque(bloque)

        periodo = _fmt_periodo_cabecera(params.fecha_desde, params.fecha_hasta)
        filas_limitadas = acum.hay_mas_filas
        return {
            "cabecera": {
                "empresa": empresa.get("razon_social") or "",
                "nit": empresa.get("nit") or "",
                "nit_etiqueta": empresa.get("nit_etiqueta") or "NIT",
                "bodega": bodega.get("descripcion") or "",
                "fecha_desde": f"{params.fecha_desde:%d/%m/%Y}",
                "fecha_hasta": f"{params.fecha_hasta:%d/%m/%Y}",
                "fecha_fmt": periodo,
                "titulo": _("Consecutivos faltantes"),
            },
            "filas": acum.filas,
            "total_faltantes": total_faltantes,
            "filas_limitadas": filas_limitadas,
            "limite_filas": params.limite,
            "offset": params.offset,
            "total_filas_disponibles": acum.filas_generadas,
        }

    @staticmethod
    def _parse_pt(raw: Any, default_pt: float) -> float:
        s = str(raw or "").strip().lower().replace("pt", "")
        try:
            return float(s) if s else default_pt
        except (TypeError, ValueError):
            return default_pt

    @classmethod
    def _contexto_pdf(
        cls, user: Any, payload: Dict[str, Any], cantidad_filas: int
    ) -> Dict[str, Any]:
        dummy_r = type("R", (), {"user": user})()
        ancho_impresora_pos_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
        ancho_impresion_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        tipografia = DocumentoImpresionService._tipografia_tirilla_pos(
            ancho_impresion_util_mm
        )
        body_pt = cls._parse_pt(tipografia.get("body"), 8.0)
        line_height_mm = body_pt * 0.3528 * 1.35
        margenes_verticales_mm = 6
        colchon_bloques_mm = 24
        # Cabecera + título + separadores + encabezado tabla + filas + total + footer
        lineas = 14 + max(1, cantidad_filas) + 6
        alto = int(
            ceil(
                (lineas * line_height_mm) + margenes_verticales_mm + colchon_bloques_mm
            )
        )
        alto = max(alto, 95)

        return {
            "payload": payload,
            "empresa": DocumentoImpresionService.get_datos_empresa(dummy_r),
            "logo_base64": DocumentoImpresionService.get_logo(dummy_r),
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm,
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "precuenta_tipografia": tipografia,
            "alto_tirilla_pos_mm": alto,
        }
