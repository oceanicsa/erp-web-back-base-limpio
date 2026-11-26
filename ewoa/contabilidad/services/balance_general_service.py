"""Servicio del informe Balance General (JSON / PDF / Excel)."""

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
from ewoa.contabilidad.errors.errores_informe_balance_general import (
    BalanceGeneralDatoRequeridoError,
    BalanceGeneralDatosInvalidosError,
    BalanceGeneralPermissionError,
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

CLASES_BALANCE_GENERAL = ("1", "2", "3")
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


class BalanceGeneralService:
    """Balance general: solo saldo final, clases 1-3, gráfica y firmas."""

    @staticmethod
    def _validar_permiso(user) -> None:
        if not user or not user.is_authenticated:
            raise BalanceGeneralPermissionError()
        if not user.has_perm("contabilidad.view_plandecuentas"):
            raise BalanceGeneralPermissionError()

    @classmethod
    def params_desde_query(cls, query_params) -> InformeSaldosParams:
        try:
            params = InformeContableSaldosService.params_desde_query(
                query_params,
                clases_permitidas=CLASES_BALANCE_GENERAL,
            )
        except ValueError as exc:
            campo = str(exc.args[0]) if exc.args else "parametros"
            if campo in ("periodo_inicial", "periodo_final", "presentacion"):
                raise BalanceGeneralDatoRequeridoError(campo) from exc
            raise BalanceGeneralDatosInvalidosError(
                "Los parámetros del informe no son válidos.",
                field=campo,
            ) from exc
        return params

    @classmethod
    def _filtros_display(cls, params: InformeSaldosParams) -> dict[str, Any]:
        return {
            "periodo_inicial": f"{params.periodo_inicial.mes:02d}/{params.periodo_inicial.anio}",
            "periodo_final": f"{params.periodo_final.mes:02d}/{params.periodo_final.anio}",
            "presentacion": ETIQUETAS_PRESENTACION.get(
                params.presentacion, params.presentacion
            ),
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
            "hijos": [cls._arbol_para_plantilla(h) for h in fila.hijos],
        }

    @classmethod
    def _arbol_para_plantilla(cls, fila: FilaInformeSaldos) -> dict[str, Any]:
        return cls._fila_para_plantilla(fila)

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
        labels = ["Activo", "Pasivo", "Patrimonio"]
        valores = [
            float(abs(grafica.get("activo", Decimal("0")))),
            float(abs(grafica.get("pasivo", Decimal("0")))),
            float(abs(grafica.get("patrimonio", Decimal("0")))),
        ]
        return GraficoVentasService._generar_grafico_svg(labels, valores, "barras")

    @classmethod
    def _validar_periodos_informe(cls, params: InformeSaldosParams) -> None:
        try:
            InformeContableSaldosService.validar_periodos(params)
        except PeriodoNotFoundError as exc:
            raise BalanceGeneralDatosInvalidosError(
                "El período indicado no existe.",
                field="periodo",
            ) from exc
        except ValueError as exc:
            if str(exc.args[0]) == "rango_periodo":
                raise BalanceGeneralDatosInvalidosError(
                    "El período inicial no puede ser posterior al período final.",
                    field="periodo_inicial",
                ) from exc
            raise

    @classmethod
    def build_report_context(
        cls,
        user,
        query_params,
        request=None,
    ) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        cls._validar_permiso(user)
        cls._validar_periodos_informe(params)
        incluir_firmas = parse_bool_param(query_params, "incluir_firmas", default=True)
        filas, grafica = InformeContableSaldosService.calcular_filas(params)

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
        filas_arbol = [cls._arbol_para_plantilla(f) for f in filas]
        tiene_datos = len(filas_planas) > 0
        return {
            "titulo_informe": "Balance general",
            "empresa": empresa,
            **logo_ctx,
            "filtros": cls._filtros_display(params),
            "filas_arbol": filas_arbol,
            "filas_planas": filas_planas,
            "sin_datos": not tiene_datos,
            "grafica": grafica,
            "grafico_svg": cls._grafica_svg(grafica) if tiene_datos else "",
            "firmas": firmas,
            "incluir_firmas": incluir_firmas,
            "fecha_generacion": datetime.now(),
            "params": params,
        }

    @classmethod
    def calcular_datos(cls, user, params: InformeSaldosParams) -> dict[str, Any]:
        cls._validar_permiso(user)
        cls._validar_periodos_informe(params)

        filas, grafica = InformeContableSaldosService.calcular_filas(params)
        return {
            "filtros": cls._filtros_display(params),
            "filas": [InformeContableSaldosService.serializar_fila(f) for f in filas],
            "grafica": {k: float(v) for k, v in grafica.items()},
            "fecha_generacion": timezone.now().isoformat(),
        }

    @classmethod
    def generar_json(cls, user, query_params) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        return {
            "message": "Balance general generado exitosamente",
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
        html = render_to_string("pdf_templates/balance_general.html", contexto)
        pdf_bytes = HTML(
            string=html,
            base_url=request.build_absolute_uri("/") if request else None,
        ).write_pdf()

        buffer = BytesIO(pdf_bytes)
        nombre = (
            f"balance_general_{params.presentacion}_"
            f"{params.periodo_inicial.anio}{params.periodo_inicial.mes:02d}_"
            f"{params.periodo_final.anio}{params.periodo_final.mes:02d}.pdf"
        )
        return FileResponse(
            buffer, as_attachment=True, filename=nombre, content_type="application/pdf"
        )

    @classmethod
    def generar_excel(cls, user, query_params, request=None) -> HttpResponse:
        from ewoa.contabilidad.services.balance_general_excel_service import (
            BalanceGeneralExcelService,
        )

        contexto = cls.build_report_context(user, query_params, request=request)
        return BalanceGeneralExcelService.export_excel(contexto)
