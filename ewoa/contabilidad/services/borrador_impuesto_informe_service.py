"""
Informe / exportación — previsualización borrador de impuestos (Fase 2).

Patrón Informes: ``GET ?formato=json|pdf|excel``. Reutiliza el payload de
:class:`~ewoa.contabilidad.services.borrador_impuesto_preview_service.BorradorImpuestoPreviewService`.
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any

from django.http import FileResponse, HttpResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoDatoRequeridoError,
    BorradorImpuestoDatosInvalidosError,
)
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    FORMULARIO_DIAN_POR_TIPO,
    MES_MAXIMO_BORRADOR_IMPUESTO,
    etiqueta_formulario_dian,
)
from ewoa.contabilidad.services.borrador_impuesto_informe_excel_service import (
    BorradorImpuestoInformeExcelService,
)
from ewoa.contabilidad.services.borrador_impuesto_permissions import (
    validar_permiso_preview,
)
from ewoa.contabilidad.services.borrador_impuesto_preview_service import (
    BorradorImpuestoPreviewService,
)
from ewoa.core.utils.exporter_excel_pdf import get_logo_por_defecto
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)


class BorradorImpuestoInformeService:
    """JSON, PDF y Excel de la previsualización persistida."""

    @classmethod
    def _filas_informe_desde_preview(
        cls, preview: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Aplana casillas estándar o actividades ICA para export tabular."""
        actividades = preview.get("actividades") or []
        if actividades:
            filas: list[dict[str, Any]] = []
            for act in actividades:
                etiqueta = act.get("municipio") or f"Actividad {act.get('orden', '')}"
                for casilla in act.get("casillas") or []:
                    fila = dict(casilla)
                    fila["actividad_orden"] = act.get("orden")
                    fila["actividad_municipio"] = etiqueta
                    fila["concepto"] = f"{etiqueta} — {casilla.get('concepto', '')}"
                    filas.append(fila)
            return filas
        return list(preview.get("casillas") or [])

    @classmethod
    def _query_int(cls, query_params, campo: str) -> int:
        raw = query_params.get(campo)
        if raw in (None, ""):
            raise BorradorImpuestoDatoRequeridoError(field=campo)
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise BorradorImpuestoDatosInvalidosError(
                f"El campo {campo} no es válido.",
                field=campo,
            ) from exc

    @classmethod
    def _parse_periodos(
        cls,
        query_params,
        *,
        anio_default: int,
        mes_default: int,
    ) -> list[tuple[int, int]]:
        """
        Resuelve la lista de períodos a mostrar en el informe.

        Soporta:
        - ``periodos=01/2026,02/2026`` o ``2026-01,2026-02``
        - ``meses=1,2,3`` (con el ``anio`` de la query)
        - ``mes`` repetido (``mes=1&mes=2``) con el mismo año
        - fallback: ``anio`` + ``mes`` único
        """
        periodos: list[tuple[int, int]] = []

        raw_periodos = query_params.get("periodos")
        if raw_periodos not in (None, ""):
            for part in str(raw_periodos).replace(";", ",").split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    if "/" in part:
                        mes_s, anio_s = part.split("/", 1)
                        periodos.append((int(anio_s), int(mes_s)))
                    elif "-" in part:
                        anio_s, mes_s = part.split("-", 1)
                        periodos.append((int(anio_s), int(mes_s)))
                    else:
                        raise ValueError(part)
                except (TypeError, ValueError) as exc:
                    raise BorradorImpuestoDatosInvalidosError(
                        "El campo periodos no es válido. Use MM/AAAA o AAAA-MM.",
                        field="periodos",
                    ) from exc

        raw_meses = query_params.get("meses")
        if raw_meses not in (None, ""):
            for part in str(raw_meses).replace(";", ",").split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    periodos.append((anio_default, int(part)))
                except (TypeError, ValueError) as exc:
                    raise BorradorImpuestoDatosInvalidosError(
                        "El campo meses no es válido.",
                        field="meses",
                    ) from exc

        if hasattr(query_params, "getlist"):
            for mes_raw in query_params.getlist("mes"):
                if mes_raw in (None, ""):
                    continue
                try:
                    periodos.append((anio_default, int(mes_raw)))
                except (TypeError, ValueError) as exc:
                    raise BorradorImpuestoDatosInvalidosError(
                        "El mes no es válido.",
                        field="mes",
                    ) from exc

        if not periodos:
            periodos = [(anio_default, mes_default)]

        # Deduplicar conservando orden
        vistos: set[tuple[int, int]] = set()
        unicos: list[tuple[int, int]] = []
        for anio_p, mes_p in periodos:
            if mes_p < 1 or mes_p > MES_MAXIMO_BORRADOR_IMPUESTO:
                raise BorradorImpuestoDatosInvalidosError(
                    "El mes debe estar entre 1 y 12.",
                    field="mes",
                )
            clave = (anio_p, mes_p)
            if clave in vistos:
                continue
            vistos.add(clave)
            unicos.append(clave)

        unicos.sort(key=lambda p: (p[0], p[1]))
        return unicos

    @classmethod
    def _formato_periodos(cls, periodos: list[tuple[int, int]]) -> str:
        """Una etiqueta: «03/2026» o «01/2026, 02/2026»."""
        return ", ".join(f"{mes:02d}/{anio}" for anio, mes in periodos)

    @classmethod
    def _logo_context(cls, request) -> dict[str, str]:
        """Logo de empresa o, si no hay, logo Oceanic por defecto."""
        logo_ctx = (
            DocumentoImpresionService.get_logo_context(request) if request else {}
        )
        if logo_ctx.get("logo_base64"):
            return logo_ctx
        try:
            logo_default = get_logo_por_defecto()
            # El archivo estático de Oceanic es JPEG (magic FF D8).
            mime = "image/jpeg"
            raw = (logo_default or "").strip()
            if raw.startswith("/9j/"):
                mime = "image/jpeg"
            elif raw.startswith("iVBOR"):
                mime = "image/png"
            return {"logo_base64": logo_default, "logo_mime_type": mime}
        except Exception:
            return {"logo_base64": "", "logo_mime_type": ""}

    @classmethod
    def build_report_context(
        cls,
        user,
        query_params,
        request=None,
    ) -> dict[str, Any]:
        """Arma contexto común para plantilla PDF y Excel."""
        validar_permiso_preview(user)
        tipo = cls._query_int(query_params, "tipo_impuesto")
        anio = cls._query_int(query_params, "anio")
        # mes: si viene listado (periodos/meses), el first se usa para cargar preview
        mes_raw = query_params.get("mes")
        if mes_raw in (None, "") and query_params.get("meses"):
            mes_raw = str(query_params.get("meses")).split(",")[0].strip()
        if mes_raw in (None, "") and query_params.get("periodos"):
            # Tomar el primero de periodos=MM/AAAA,...
            primero = str(query_params.get("periodos")).split(",")[0].strip()
            if "/" in primero:
                mes_raw = primero.split("/", 1)[0]
            elif "-" in primero:
                mes_raw = primero.split("-", 1)[1]
        if mes_raw in (None, ""):
            raise BorradorImpuestoDatoRequeridoError(field="mes")
        try:
            mes = int(mes_raw)
        except (TypeError, ValueError) as exc:
            raise BorradorImpuestoDatosInvalidosError(
                "El campo mes no es válido.",
                field="mes",
            ) from exc

        periodos = cls._parse_periodos(query_params, anio_default=anio, mes_default=mes)
        # Preview se carga con el primer período (declaración persistida).
        anio_prev, mes_prev = periodos[0]

        preview = BorradorImpuestoPreviewService.obtener_preview(
            user,
            tipo_impuesto=tipo,
            anio=anio_prev,
            mes=mes_prev,
        )
        empresa = (
            DocumentoImpresionService.get_datos_empresa(request) if request else {}
        )
        logo_ctx = cls._logo_context(request)

        formulario_codigo = FORMULARIO_DIAN_POR_TIPO.get(tipo, "")
        formulario_label = etiqueta_formulario_dian(tipo)
        filas = cls._filas_informe_desde_preview(preview)
        periodo_txt = cls._formato_periodos(periodos)
        stamp = "_".join(f"{a}{m:02d}" for a, m in periodos[:4])
        return {
            "titulo_informe": "Borrador de impuestos",
            # Debajo del título, mismo texto que Formulario: «300 - IVA», etc.
            "subtitulo_informe": formulario_label,
            "empresa": empresa,
            **logo_ctx,
            "filtros": {
                "periodo": periodo_txt,
                "periodos": [
                    {"anio": a, "mes": m, "etiqueta": f"{m:02d}/{a}"}
                    for a, m in periodos
                ],
                "formulario_dian": formulario_label,
                "formulario_dian_codigo": formulario_codigo,
                "estado": preview.get("estado_descripcion"),
            },
            "preview": preview,
            "casillas": filas,
            "es_ica": bool(preview.get("actividades")),
            "sin_datos": len(filas) == 0,
            "fecha_generacion": datetime.now(),
            "nombre_archivo": f"borrador_impuestos_{formulario_codigo}_{stamp}.xlsx",
            "nombre_pdf": f"borrador_impuestos_{formulario_codigo}_{stamp}.pdf",
        }

    @classmethod
    def generar_json(cls, user, query_params) -> dict[str, Any]:
        ctx = cls.build_report_context(user, query_params)
        return {
            "message": "Previsualización borrador de impuestos",
            "data": ctx["preview"],
        }

    @classmethod
    def generar_pdf(cls, user, query_params, request=None) -> FileResponse:
        ctx = cls.build_report_context(user, query_params, request=request)
        html = render_to_string("pdf_templates/borrador_impuesto_preview.html", ctx)
        pdf_bytes = HTML(string=html).write_pdf()
        buffer = BytesIO(pdf_bytes)
        return FileResponse(
            buffer,
            as_attachment=True,
            filename=ctx["nombre_pdf"],
            content_type="application/pdf",
        )

    @classmethod
    def generar_excel(cls, user, query_params, request=None) -> HttpResponse:
        ctx = cls.build_report_context(user, query_params, request=request)
        return BorradorImpuestoInformeExcelService.export_excel(ctx)
