"""Servicio del informe Estado de Resultados (JSON / PDF / Excel)."""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from django.http import FileResponse, HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.contabilidad.errors.errores_informe_estado_resultados import (
    EstadoResultadosDatoRequeridoError,
    EstadoResultadosDatosInvalidosError,
    EstadoResultadosPermissionError,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.configuracion_contabilidad_service import (
    ConfiguracionContabilidadService,
)
from ewoa.contabilidad.services.informe_contable_saldos_service import (
    FilaInformeSaldos,
    InformeContableSaldosService,
    InformeSaldosParams,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.grafico_ventas_service import GraficoVentasService
from ewoa.utils.request_parsers import parse_bool_param

logger = logging.getLogger(__name__)

CLASES_ESTADO_RESULTADOS = ("4", "5", "6", "7")


class ClaseEstadoResultados:
    """Parámetro ``clase``: T = todas (4-7) o un dígito PUC 4, 5, 6, 7."""

    TODAS = "T"
    VALIDAS = frozenset({TODAS, "4", "5", "6", "7"})


ETIQUETAS_CLASE = {
    "T": "Todas (4-7)",
    "4": "Ingresos",
    "5": "Gastos",
    "6": "Costos de venta",
    "7": "Costos de producción",
}
ETIQUETAS_PRESENTACION = {
    "T": "Total",
    "M": "Mayor",
    "D": "Detalle",
    "N1": "Nivel 1",
    "N2": "Nivel 2",
    "N3": "Nivel 3",
    "N4": "Nivel 4",
    "N5": "Nivel 5",
    "N6": "Nivel 6",
}


class EstadoResultadosService:
    """Estado de resultados: solo saldo final, clases 4-7, utilidad y gráfica."""

    @staticmethod
    def _validar_permiso(user) -> None:
        if not user or not user.is_authenticated:
            raise EstadoResultadosPermissionError()
        if not user.has_perm("contabilidad.view_plandecuentas"):
            raise EstadoResultadosPermissionError()

    @classmethod
    def _parse_clase(cls, query_params) -> tuple[str, tuple[str, ...]]:
        clase = (
            (query_params.get("clase") or ClaseEstadoResultados.TODAS).strip().upper()
        )
        if clase not in ClaseEstadoResultados.VALIDAS:
            raise EstadoResultadosDatosInvalidosError(
                "La clase debe ser T, 4, 5, 6 o 7.",
                field="clase",
            )
        if clase == ClaseEstadoResultados.TODAS:
            return clase, CLASES_ESTADO_RESULTADOS
        return clase, (clase,)

    @classmethod
    def params_desde_query(cls, query_params) -> InformeSaldosParams:
        try:
            clase, clases_permitidas = cls._parse_clase(query_params)
            params = InformeContableSaldosService.params_desde_query(
                query_params,
                clases_permitidas=clases_permitidas,
            )
        except ValueError as exc:
            campo = str(exc.args[0]) if exc.args else "parametros"
            if campo in ("periodo_inicial", "periodo_final", "presentacion"):
                raise EstadoResultadosDatoRequeridoError(campo) from exc
            raise EstadoResultadosDatosInvalidosError(
                "Los parámetros del informe no son válidos.",
                field=campo,
            ) from exc
        params.clase = clase
        return params

    @classmethod
    def _filtros_display(cls, params: InformeSaldosParams) -> dict[str, Any]:
        return {
            "periodo_inicial": f"{params.periodo_inicial.mes:02d}/{params.periodo_inicial.anio}",
            "periodo_final": f"{params.periodo_final.mes:02d}/{params.periodo_final.anio}",
            "presentacion": ETIQUETAS_PRESENTACION.get(
                params.presentacion, params.presentacion
            ),
            "clase": ETIQUETAS_CLASE.get(params.clase, params.clase),
            "saldos_terceros": "Sí" if params.saldos_terceros else "No",
            "mostrar_saldos_cero": "Sí" if params.mostrar_saldos_cero else "No",
        }

    @classmethod
    def _fila_para_plantilla(cls, fila: FilaInformeSaldos) -> dict[str, Any]:
        return {
            "cuenta": fila.cuenta,
            "nombre_cuenta": fila.nombre_cuenta,
            "indent": fila.indent,
            "es_tercero": fila.es_tercero,
            "es_mayor": fila.tipo_cuenta == TipoCuentaChoices.MAYOR
            and not fila.es_tercero,
            "nit": fila.nit,
            "nit_descripcion": fila.nit_descripcion,
            "saldo_final": fila.saldo_final,
            "hijos": [cls._fila_para_plantilla(h) for h in fila.hijos],
        }

    @classmethod
    def _filas_planas(cls, filas: list[FilaInformeSaldos]) -> list[dict[str, Any]]:
        planas: list[dict[str, Any]] = []

        def _visitar(nodo: FilaInformeSaldos) -> None:
            planas.append(cls._fila_para_plantilla(nodo))
            for hijo in nodo.hijos:
                _visitar(hijo)

        for fila in filas:
            _visitar(fila)
        return planas

    @classmethod
    def _grafica_svg(cls, grafica: dict[str, Decimal]) -> str:
        labels = [
            "Ingresos",
            "Gastos",
            "Costos de ventas",
            "Costos de producción",
        ]
        valores = [
            float(abs(grafica.get("ingresos", Decimal("0")))),
            float(abs(grafica.get("gastos", Decimal("0")))),
            float(abs(grafica.get("costos_ventas", Decimal("0")))),
            float(abs(grafica.get("costos_produccion", Decimal("0")))),
        ]
        return GraficoVentasService._generar_grafico_svg(labels, valores, "barras")

    @classmethod
    def build_report_context(
        cls,
        user,
        query_params,
        request=None,
    ) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        cls._validar_permiso(user)
        InformeContableSaldosService.validar_periodos(params)
        incluir_firmas = parse_bool_param(query_params, "incluir_firmas", default=True)
        filas, grafica, utilidad = (
            InformeContableSaldosService.calcular_estado_resultados(params)
        )

        empresa = (
            DocumentoImpresionService.get_datos_empresa(request) if request else {}
        )
        logo_ctx = (
            DocumentoImpresionService.get_logo_context(request) if request else {}
        )
        firmas = (
            ConfiguracionContabilidadService.firmas_para_informe()
            if incluir_firmas
            else {}
        )

        filas_planas = cls._filas_planas(filas)
        filas_arbol = [cls._fila_para_plantilla(f) for f in filas]
        tiene_datos = len(filas_planas) > 0
        return {
            "titulo_informe": "Estado de resultados",
            "empresa": empresa,
            **logo_ctx,
            "filtros": cls._filtros_display(params),
            "filas_arbol": filas_arbol,
            "filas_planas": filas_planas,
            "sin_datos": not tiene_datos,
            "grafica": grafica,
            "utilidad": utilidad,
            "grafico_svg": cls._grafica_svg(grafica) if tiene_datos else "",
            "firmas": firmas,
            "incluir_firmas": incluir_firmas,
            "fecha_generacion": datetime.now(),
            "params": params,
        }

    @classmethod
    def calcular_datos(cls, user, params: InformeSaldosParams) -> dict[str, Any]:
        cls._validar_permiso(user)
        try:
            InformeContableSaldosService.validar_periodos(params)
        except PeriodoNotFoundError as exc:
            raise EstadoResultadosDatosInvalidosError(
                "El período indicado no existe.",
                field="periodo",
            ) from exc
        except ValueError as exc:
            if str(exc.args[0]) == "rango_periodo":
                raise EstadoResultadosDatosInvalidosError(
                    "El período inicial no puede ser posterior al período final.",
                    field="periodo_inicial",
                ) from exc
            raise

        filas, grafica, utilidad = (
            InformeContableSaldosService.calcular_estado_resultados(params)
        )
        return {
            "filtros": cls._filtros_display(params),
            "filas": [InformeContableSaldosService.serializar_fila(f) for f in filas],
            "grafica": {k: float(v) for k, v in grafica.items()},
            "utilidad": float(utilidad),
            "fecha_generacion": timezone.now().isoformat(),
        }

    @classmethod
    def generar_json(cls, user, query_params) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        return {
            "message": "Estado de resultados generado exitosamente",
            "data": data,
        }

    @classmethod
    def generar_pdf(
        cls,
        user,
        query_params,
        request=None,
    ) -> FileResponse:
        contexto = cls.build_report_context(user, query_params, request=request)
        params = contexto["params"]
        html = render_to_string("pdf_templates/estado_resultados.html", contexto)
        pdf_bytes = HTML(
            string=html,
            base_url=request.build_absolute_uri("/") if request else None,
        ).write_pdf()

        buffer = BytesIO(pdf_bytes)
        nombre = (
            f"estado_resultados_{params.presentacion}_"
            f"{params.periodo_inicial.anio}{params.periodo_inicial.mes:02d}_"
            f"{params.periodo_final.anio}{params.periodo_final.mes:02d}.pdf"
        )
        return FileResponse(
            buffer, as_attachment=True, filename=nombre, content_type="application/pdf"
        )

    @classmethod
    def generar_excel(cls, user, query_params, request=None) -> HttpResponse:
        from ewoa.contabilidad.services.estado_resultados_excel_service import (
            EstadoResultadosExcelService,
        )

        contexto = cls.build_report_context(user, query_params, request=request)
        return EstadoResultadosExcelService.export_excel(contexto)
