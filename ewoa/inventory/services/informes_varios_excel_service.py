"""
Informes Varios Excel Service
================================
Genera informes Excel de documentos de inventario usando xlsxwriter.

Soporta dos tipos de informes:
1. Totalizado por Documento: Resumen de documentos con totales por tipo.
2. Detallado por Documento: Detalle de items con análisis de entradas/salidas.

Secciones del Excel generado:
1. Encabezado con datos de empresa y título del informe.
2. Filtros aplicados (fechas, tipos de documento, bodegas, productos, etc.).
3. Tabla de datos (documentos o items según el tipo de reporte).
4. Total general.
5. Resumen estadístico (tarjetas de métricas).
6. Gráfico de dona: Distribución por tipo de documento.

Arquitectura (Separation of Concerns):
- La lógica de negocio (cálculo de datos, filtrado, estadísticas, distribución)
  está centralizada en `InformesVariosService.calcular_datos_totalizado` y
  `InformesVariosService.calcular_datos_detallado`.
- Este servicio se encarga exclusivamente de la generación del archivo Excel
  (formatos, estilos, gráficos xlsxwriter), consumiendo los DTOs de datos
  ya calculados.
"""

# Plantilla xlsxwriter compartida entre informes de inventario.
# pylint: disable=duplicate-code

import logging
from datetime import date, datetime
from io import BytesIO
from typing import Dict, List

import xlsxwriter
from django.http import HttpResponse

from ewoa.core.constants.informe_chart_colors import (
    INFORME_CHART_PALETTE_EXCEL as PALETA_CHART,
)
from ewoa.core.utils.informe_tabla_alineacion import (
    ALINEACION_CELDA_INFORME,
    MIME_TIPO_EXCEL,
)
from ewoa.inventory.mensajes_informes import MENSAJE_INFORME_SIN_DATOS
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.informes_varios_service import (
    REPORTE_DETALLADO_POR_DOCUMENTO,
    REPORTE_TOTALIZADO_POR_DOCUMENTO,
    InformesVariosParamsDTO,
    InformesVariosService,
)
from ewoa.utils.date_utils import validar_rango_fechas

logger = logging.getLogger(__name__)

# =============================================================================
# CONSTANTES DE DISEÑO
# =============================================================================

# Paleta de colores corporativa (consistente con el PDF)
COLOR_AZUL_OSCURO = "#1E3A5F"
COLOR_AZUL_HEADER = "#2C5F8A"
COLOR_GRIS_CLARO = "#F1F5F9"
COLOR_GRIS_MEDIO = "#E2E8F0"
COLOR_GRIS_LABEL = "#64748B"
COLOR_VERDE = "#059669"
COLOR_ROJO = "#DC2626"
COLOR_NARANJA = "#F97316"
COLOR_VIOLETA = "#8B5CF6"
COLOR_BLANCO = "#FFFFFF"
COLOR_FONDO_INFO = "#F8FAFC"

# Paleta gráficos — ver ewoa.core.constants.informe_chart_colors

# Anchos de columna — Informe Totalizado (8 columnas)
COL_WIDTH_TIPO_DOC = 18
COL_WIDTH_PREFIJO = 8
COL_WIDTH_NUMERO = 10
COL_WIDTH_FECHA = 11
COL_WIDTH_DOC_EXT = 12
COL_WIDTH_NIT = 12
COL_WIDTH_TERCERO = 30
COL_WIDTH_VALOR = 18

TOTAL_COLS_TOTALIZADO = 8
LAST_COL_TOTALIZADO = TOTAL_COLS_TOTALIZADO - 1

# Anchos de columna — Informe Detallado (9 columnas)
COL_WIDTH_TIPO_DOC_DET = 14
COL_WIDTH_NUMERO_DET = 9
COL_WIDTH_FECHA_DET = 10
COL_WIDTH_BODEGA = 12
COL_WIDTH_CODIGO = 10
COL_WIDTH_PRODUCTO = 22
COL_WIDTH_CANTIDAD = 10
COL_WIDTH_VLR_UNIT = 14
COL_WIDTH_VLR_TOTAL = 16

TOTAL_COLS_DETALLADO = 9
LAST_COL_DETALLADO = TOTAL_COLS_DETALLADO - 1

# Umbral máximo de segmentos visibles en la dona
MAX_SEGMENTOS_DONA = 6


# =============================================================================
# SERVICIO PRINCIPAL
# =============================================================================


class InformesVariosExcelService:
    """Servicio para generar informes Excel de documentos de inventario.

    Utiliza xlsxwriter para crear un archivo Excel profesional con:
    - Formatos condicionales y estilos corporativos.
    - Tabla de datos según tipo de reporte (totalizado o detallado).
    - Resumen estadístico con tarjetas de métricas.
    - Gráfico de dona: Distribución por tipo de documento.
    """

    # =========================================================================
    # MÉTODO PRINCIPAL: Exportación a Excel
    # =========================================================================

    @classmethod
    def generar_informe_excel(
        cls,
        request,
        params: InformesVariosParamsDTO,
    ) -> HttpResponse:
        """Genera el Excel del informe varios según el tipo seleccionado.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado y configuración.

        Returns:
            HttpResponse con el archivo Excel (.xlsx).

        Raises:
            ValueError: Si las fechas son inválidas, el tipo de reporte no es válido
                       o no hay datos para el informe.
        """
        # --- Validar fechas ---
        fecha_desde, fecha_hasta = validar_rango_fechas(
            params.fecha_desde, params.fecha_hasta
        )

        # --- Validar tipo de reporte ---
        if params.reporte not in [
            REPORTE_TOTALIZADO_POR_DOCUMENTO,
            REPORTE_DETALLADO_POR_DOCUMENTO,
        ]:
            logger.error(f"Tipo de reporte inválido: {params.reporte}")
            raise ValueError(f"Tipo de reporte inválido: {params.reporte}")

        # Documentos filtrados (InformesVariosService._obtener_documentos_filtrados)
        documentos_qs = InformesVariosService._obtener_documentos_filtrados(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            params=params,
        )

        if not documentos_qs.exists():
            logger.info(
                "Informe Varios Excel sin documentos: %s",
                InformesVariosService._construir_mensaje_sin_datos(params),
            )

        # --- Generar informe según tipo ---
        if params.reporte == REPORTE_TOTALIZADO_POR_DOCUMENTO:
            return cls._generar_excel_totalizado(
                request, documentos_qs, fecha_desde, fecha_hasta, params
            )
        # REPORTE_DETALLADO_POR_DOCUMENTO
        return cls._generar_excel_detallado(
            request, documentos_qs, fecha_desde, fecha_hasta, params
        )

    # =========================================================================
    # INFORME TOTALIZADO - EXCEL
    # =========================================================================

    @classmethod
    def _generar_excel_totalizado(
        cls,
        request,
        documentos_qs,
        fecha_desde: date,
        fecha_hasta: date,
        params: InformesVariosParamsDTO,
    ) -> HttpResponse:
        """Genera el Excel del informe totalizado por documento.

        Delega el cálculo de datos a `InformesVariosService.calcular_datos_totalizado` y
        se limita a construir el workbook Excel con los datos resultantes.
        """
        # --- Calcular datos (lógica centralizada, compartida con PDF) ---
        datos = InformesVariosService.calcular_datos_totalizado(documentos_qs)

        # --- Obtener datos de empresa y filtros ---
        empresa = DocumentoImpresionService.get_datos_empresa(request)
        filtros_display = InformesVariosService._construir_filtros_display(
            fecha_desde, fecha_hasta, params
        )

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        formatos = cls._crear_formatos_totalizado(workbook)

        ws = workbook.add_worksheet("Totalizado por Documento")
        ws.set_landscape()
        ws.set_paper(1)  # Letter
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        ws.hide_gridlines(2)
        ws.set_print_scale(85)

        # Configurar anchos de columna
        ws.set_column(0, 0, COL_WIDTH_TIPO_DOC)
        ws.set_column(1, 1, COL_WIDTH_PREFIJO)
        ws.set_column(2, 2, COL_WIDTH_NUMERO)
        ws.set_column(3, 3, COL_WIDTH_FECHA)
        ws.set_column(4, 4, COL_WIDTH_DOC_EXT)
        ws.set_column(5, 5, COL_WIDTH_NIT)
        ws.set_column(6, 6, COL_WIDTH_TERCERO)
        ws.set_column(7, 7, COL_WIDTH_VALOR)

        row = 0

        # Sección 1: Encabezado
        row = cls._escribir_encabezado_totalizado(
            ws, formatos, row, empresa, fecha_desde, fecha_hasta
        )

        # Sección 2: Filtros
        row = cls._escribir_filtros(
            ws, formatos, row, filtros_display, LAST_COL_TOTALIZADO
        )

        # Sección 3: Tabla de documentos
        row = cls._escribir_tabla_documentos(
            ws, formatos, row, datos.documentos_data, float(datos.total_valor)
        )

        # Sección 4: Resumen estadístico
        row = cls._escribir_resumen_totalizado(
            ws,
            formatos,
            row,
            len(datos.documentos_data),
            float(datos.total_entradas),
            float(datos.total_salidas),
            float(datos.total_valor),
            datos.pct_entradas,
            datos.pct_salidas,
        )

        # Sección 5: Gráfico de distribución
        if len(datos.grafico_distribucion) > 1:
            cls._insertar_grafico_dona(
                workbook,
                ws,
                row,
                datos.grafico_distribucion,
                len(datos.documentos_data),
                LAST_COL_TOTALIZADO,
                "Distribución de Documentos por Tipo",
                "documentos",
            )

        # Cerrar y responder
        workbook.close()
        output.seek(0)

        nombre_archivo = (
            f"informe_totalizado_{fecha_desde:%Y%m%d}_{fecha_hasta:%Y%m%d}.xlsx"
        )
        logger.info("Excel Informe Totalizado generado: %s", nombre_archivo)

        response = HttpResponse(
            output.getvalue(),
            content_type=MIME_TIPO_EXCEL,
        )
        response["Content-Disposition"] = f'attachment; filename="{nombre_archivo}"'
        return response

    # =========================================================================
    # INFORME DETALLADO - EXCEL
    # =========================================================================

    @classmethod
    def _generar_excel_detallado(
        cls,
        request,
        documentos_qs,
        fecha_desde: date,
        fecha_hasta: date,
        params: InformesVariosParamsDTO,
    ) -> HttpResponse:
        """Genera el Excel del informe detallado por documento.

        Delega el cálculo de datos a `InformesVariosService.calcular_datos_detallado` y
        se limita a construir el workbook Excel con los datos resultantes.
        """
        # --- Calcular datos (lógica centralizada, compartida con PDF) ---
        datos = InformesVariosService.calcular_datos_detallado(documentos_qs, params)

        # --- Obtener datos de empresa y filtros ---
        empresa = DocumentoImpresionService.get_datos_empresa(request)
        filtros_display = InformesVariosService._construir_filtros_display(
            fecha_desde, fecha_hasta, params
        )

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        formatos = cls._crear_formatos_detallado(workbook)

        ws = workbook.add_worksheet("Detallado por Documento")
        ws.set_landscape()
        ws.set_paper(1)  # Letter
        ws.set_margins(left=0.3, right=0.3, top=0.4, bottom=0.4)
        ws.hide_gridlines(2)
        ws.set_print_scale(80)

        # Configurar anchos de columna
        ws.set_column(0, 0, COL_WIDTH_TIPO_DOC_DET)
        ws.set_column(1, 1, COL_WIDTH_NUMERO_DET)
        ws.set_column(2, 2, COL_WIDTH_FECHA_DET)
        ws.set_column(3, 3, COL_WIDTH_BODEGA)
        ws.set_column(4, 4, COL_WIDTH_CODIGO)
        ws.set_column(5, 5, COL_WIDTH_PRODUCTO)
        ws.set_column(6, 6, COL_WIDTH_CANTIDAD)
        ws.set_column(7, 7, COL_WIDTH_VLR_UNIT)
        ws.set_column(8, 8, COL_WIDTH_VLR_TOTAL)

        row = 0

        # Sección 1: Encabezado
        row = cls._escribir_encabezado_detallado(
            ws, formatos, row, empresa, fecha_desde, fecha_hasta
        )

        # Sección 2: Filtros
        row = cls._escribir_filtros(
            ws, formatos, row, filtros_display, LAST_COL_DETALLADO
        )

        # Sección 3: Tabla de items
        row = cls._escribir_tabla_items(
            ws, formatos, row, datos.items_data, float(datos.total_valor)
        )

        # Sección 4: Resumen estadístico
        row = cls._escribir_resumen_detallado(
            ws,
            formatos,
            row,
            len(datos.items_data),
            float(datos.total_entradas),
            float(datos.total_salidas),
            float(datos.total_valor),
            datos.pct_entradas,
            datos.pct_salidas,
        )

        # Sección 5: Gráfico de distribución
        if len(datos.grafico_distribucion) > 1:
            cls._insertar_grafico_dona(
                workbook,
                ws,
                row,
                datos.grafico_distribucion,
                len(datos.items_data),
                LAST_COL_DETALLADO,
                "Distribución de Items por Tipo de Documento",
                "items",
            )

        # Cerrar y responder
        workbook.close()
        output.seek(0)

        nombre_archivo = (
            f"informe_detallado_{fecha_desde:%Y%m%d}_{fecha_hasta:%Y%m%d}.xlsx"
        )
        logger.info("Excel Informe Detallado generado: %s", nombre_archivo)

        response = HttpResponse(
            output.getvalue(),
            content_type=MIME_TIPO_EXCEL,
        )
        response["Content-Disposition"] = f'attachment; filename="{nombre_archivo}"'
        return response

    # =========================================================================
    # FORMATOS
    # =========================================================================

    @classmethod
    def _crear_formatos_totalizado(cls, workbook: xlsxwriter.Workbook) -> Dict:
        """
        Crea formatos para el informe totalizado.
        """
        return cls._crear_formatos_base(workbook, TOTAL_COLS_TOTALIZADO)

    @classmethod
    def _crear_formatos_detallado(cls, workbook: xlsxwriter.Workbook) -> Dict:
        """
        Crea formatos para el informe detallado.
        """
        return cls._crear_formatos_base(workbook, TOTAL_COLS_DETALLADO)

    @classmethod
    def _crear_formatos_base(
        cls, workbook: xlsxwriter.Workbook, total_cols: int
    ) -> Dict:
        """
        Crea todos los formatos reutilizables del libro Excel.
        """
        base = {"font_name": "Calibri"}

        def fmt(**kwargs):
            props = {**base, **kwargs}
            return workbook.add_format(props)

        return {
            # --- Encabezado ---
            "titulo": fmt(
                bold=True,
                font_size=14,
                font_color=COLOR_AZUL_OSCURO,
                bottom=2,
                bottom_color=COLOR_AZUL_HEADER,
            ),
            "subtitulo": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_HEADER,
            ),
            "fecha_rango": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
            ),
            "fecha_generacion": fmt(
                italic=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
            ),
            # --- Secciones ---
            "seccion_header": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
                bottom=1,
                bottom_color=COLOR_AZUL_OSCURO,
            ),
            # --- Filtros ---
            "filtro_label": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_FONDO_INFO,
            ),
            "filtro_valor": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
            ),
            # --- Tabla encabezados ---
            "tabla_header": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                text_wrap=True,
                border=1,
                border_color=COLOR_GRIS_MEDIO,
            ),
            # --- Celdas de datos ---
            "celda": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_left": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_bold": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_moneda": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_cantidad": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Fila alterna ---
            "celda_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_left_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_bold_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_moneda_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_cantidad_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            # --- Total general ---
            "total_label": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "total_moneda": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "total_vacio": fmt(
                bg_color=COLOR_GRIS_MEDIO,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Resumen ---
            "resumen_header": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
            ),
            "resumen_label": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_GRIS_CLARO,
                left=1,
                left_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_moneda": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_pct": fmt(
                italic=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                align=ALINEACION_CELDA_INFORME,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Sin datos ---
            "sin_datos": fmt(
                italic=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
            ),
        }

    # =========================================================================
    # ENCABEZADOS
    # =========================================================================

    @classmethod
    def _escribir_encabezado_totalizado(
        cls,
        ws,
        formatos: Dict,
        row: int,
        empresa: Dict,
        fecha_desde: date,
        fecha_hasta: date,
    ) -> int:
        """
        Escribe el encabezado del informe totalizado.
        """
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL_TOTALIZADO,
            "INFORMES VARIOS — Totalizado por Documento",
            formatos["titulo"],
        )
        row += 1

        razon_social = empresa.get("razon_social", "N/A")
        nit = empresa.get("nit", "N/A")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL_TOTALIZADO,
            f"{razon_social}  •  NIT: {nit}",
            formatos["subtitulo"],
        )
        row += 1

        ws.merge_range(
            row,
            0,
            row,
            LAST_COL_TOTALIZADO,
            f"Rango de fechas: {fecha_desde:%Y/%m/%d} — {fecha_hasta:%Y/%m/%d}",
            formatos["fecha_rango"],
        )
        row += 1

        fecha_gen = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL_TOTALIZADO,
            f"Fecha de generación: {fecha_gen}",
            formatos["fecha_generacion"],
        )
        row += 2

        return row

    @classmethod
    def _escribir_encabezado_detallado(
        cls,
        ws,
        formatos: Dict,
        row: int,
        empresa: Dict,
        fecha_desde: date,
        fecha_hasta: date,
    ) -> int:
        """
        Escribe el encabezado del informe detallado.
        """
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL_DETALLADO,
            "INFORMES VARIOS — Detallado por Documento",
            formatos["titulo"],
        )
        row += 1

        razon_social = empresa.get("razon_social", "N/A")
        nit = empresa.get("nit", "N/A")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL_DETALLADO,
            f"{razon_social}  •  NIT: {nit}",
            formatos["subtitulo"],
        )
        row += 1

        ws.merge_range(
            row,
            0,
            row,
            LAST_COL_DETALLADO,
            f"Rango de fechas: {fecha_desde:%Y/%m/%d} — {fecha_hasta:%Y/%m/%d}",
            formatos["fecha_rango"],
        )
        row += 1

        fecha_gen = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL_DETALLADO,
            f"Fecha de generación: {fecha_gen}",
            formatos["fecha_generacion"],
        )
        row += 2

        return row

    # =========================================================================
    # FILTROS
    # =========================================================================

    @classmethod
    def _escribir_filtros(
        cls, ws, formatos: Dict, row: int, filtros: Dict, last_col: int
    ) -> int:
        """
        Escribe los filtros aplicados al reporte.
        """
        # Verificar si hay filtros para mostrar
        tiene_filtros = any(
            [
                filtros.get("numero_desde"),
                filtros.get("numero_hasta"),
                filtros.get("prefijo"),
                filtros.get("tipos_documento_nombres"),
                filtros.get("tercero_nombre"),
                filtros.get("vendedores_nombres"),
                filtros.get("formas_pago_nombres"),
                filtros.get("bodegas_nombres"),
                filtros.get("bodegas_destino_nombres"),
                filtros.get("producto_nombre"),
                filtros.get("grupos_nombres"),
                filtros.get("subgrupos_nombres"),
                filtros.get("tipos_inventario_nombres"),
                filtros.get("unidades_medida_nombres"),
                filtros.get("referencia"),
            ]
        )

        if not tiene_filtros:
            return row

        ws.merge_range(
            row, 0, row, last_col, "  Filtros Aplicados", formatos["seccion_header"]
        )
        row += 1

        def _escribir_filtro(ws, row, label, valor, formatos, last_col):
            ws.write(row, 0, label, formatos["filtro_label"])
            ws.merge_range(row, 1, row, last_col, valor, formatos["filtro_valor"])
            return row + 1

        # Rango de números
        if filtros.get("numero_desde") or filtros.get("numero_hasta"):
            rango_num = ""
            if filtros.get("numero_desde"):
                rango_num += f"Desde: {filtros['numero_desde']}"
            if filtros.get("numero_hasta"):
                if rango_num:
                    rango_num += " — "
                rango_num += f"Hasta: {filtros['numero_hasta']}"
            row = _escribir_filtro(
                ws, row, "Rango Números", rango_num, formatos, last_col
            )

        if filtros.get("prefijo"):
            row = _escribir_filtro(
                ws, row, "Prefijo", filtros["prefijo"], formatos, last_col
            )

        if filtros.get("tipos_documento_nombres"):
            row = _escribir_filtro(
                ws,
                row,
                "Tipos Documento",
                ", ".join(filtros["tipos_documento_nombres"]),
                formatos,
                last_col,
            )

        if filtros.get("tercero_nombre"):
            tercero_str = (
                f"{filtros.get('tercero_nit', '')} - {filtros['tercero_nombre']}"
            )
            row = _escribir_filtro(ws, row, "Tercero", tercero_str, formatos, last_col)

        if filtros.get("vendedores_nombres"):
            row = _escribir_filtro(
                ws,
                row,
                "Vendedores",
                ", ".join(filtros["vendedores_nombres"]),
                formatos,
                last_col,
            )

        if filtros.get("formas_pago_nombres"):
            row = _escribir_filtro(
                ws,
                row,
                "Formas de Pago",
                ", ".join(filtros["formas_pago_nombres"]),
                formatos,
                last_col,
            )

        if filtros.get("bodegas_nombres"):
            row = _escribir_filtro(
                ws,
                row,
                "Bodegas",
                ", ".join(filtros["bodegas_nombres"]),
                formatos,
                last_col,
            )

        if filtros.get("bodegas_destino_nombres"):
            row = _escribir_filtro(
                ws,
                row,
                "Bodegas Destino",
                ", ".join(filtros["bodegas_destino_nombres"]),
                formatos,
                last_col,
            )

        if filtros.get("producto_nombre"):
            producto_str = (
                f"{filtros.get('producto_codigo', '')} - {filtros['producto_nombre']}"
            )
            detalles = []
            if filtros.get("producto_grupo"):
                detalles.append(f"Grupo: {filtros['producto_grupo']}")
            if filtros.get("producto_subgrupo"):
                detalles.append(f"Subgrupo: {filtros['producto_subgrupo']}")
            if filtros.get("producto_tipo_inventario"):
                detalles.append(f"Tipo: {filtros['producto_tipo_inventario']}")
            if filtros.get("producto_unidad_medida"):
                detalles.append(f"U.M.: {filtros['producto_unidad_medida']}")
            if filtros.get("producto_referencia"):
                detalles.append(f"Ref.: {filtros['producto_referencia']}")
            if detalles:
                producto_str += f"  ({' | '.join(detalles)})"
            row = _escribir_filtro(
                ws, row, "Producto", producto_str, formatos, last_col
            )
        else:
            if filtros.get("grupos_nombres"):
                row = _escribir_filtro(
                    ws,
                    row,
                    "Grupos",
                    ", ".join(filtros["grupos_nombres"]),
                    formatos,
                    last_col,
                )
            if filtros.get("subgrupos_nombres"):
                row = _escribir_filtro(
                    ws,
                    row,
                    "Subgrupos",
                    ", ".join(filtros["subgrupos_nombres"]),
                    formatos,
                    last_col,
                )
            if filtros.get("tipos_inventario_nombres"):
                row = _escribir_filtro(
                    ws,
                    row,
                    "Tipos de Inventario",
                    ", ".join(filtros["tipos_inventario_nombres"]),
                    formatos,
                    last_col,
                )
            if filtros.get("unidades_medida_nombres"):
                row = _escribir_filtro(
                    ws,
                    row,
                    "Unidades de Medida",
                    ", ".join(filtros["unidades_medida_nombres"]),
                    formatos,
                    last_col,
                )
            if filtros.get("referencia"):
                row = _escribir_filtro(
                    ws, row, "Referencia", filtros["referencia"], formatos, last_col
                )

        row += 1
        return row

    # =========================================================================
    # TABLA DE DOCUMENTOS (TOTALIZADO)
    # =========================================================================

    @classmethod
    def _escribir_tabla_documentos(
        cls, ws, formatos: Dict, row: int, documentos: List[Dict], total_valor: float
    ) -> int:
        """
        Escribe la tabla de documentos totalizados.
        """
        if not documentos:
            ws.merge_range(
                row,
                0,
                row,
                LAST_COL_TOTALIZADO,
                MENSAJE_INFORME_SIN_DATOS,
                formatos["sin_datos"],
            )
            row += 2
            return row

        # Encabezados
        headers = [
            "Tipo Documento",
            "Prefijo",
            "Número",
            "Fecha",
            "Doc. Externo",
            "NIT",
            "Tercero",
            "Valor",
        ]
        for col, header in enumerate(headers):
            ws.write(row, col, header, formatos["tabla_header"])
        ws.set_row(row, 20)
        row += 1

        # Freeze panes
        ws.freeze_panes(row, 0)

        # Filas de datos
        for idx, doc in enumerate(documentos):
            is_alt = idx % 2 == 1
            celda = formatos["celda_alt"] if is_alt else formatos["celda"]
            celda_left = (
                formatos["celda_left_alt"] if is_alt else formatos["celda_left"]
            )
            celda_bold = (
                formatos["celda_bold_alt"] if is_alt else formatos["celda_bold"]
            )
            celda_moneda = (
                formatos["celda_moneda_alt"] if is_alt else formatos["celda_moneda"]
            )

            ws.write(row, 0, doc.get("tipo_documento", ""), celda)
            ws.write(row, 1, doc.get("prefijo", "") or "-", celda)
            ws.write(row, 2, doc.get("numero", ""), celda_bold)
            fecha = doc.get("fecha")
            fecha_str = fecha.strftime("%Y/%m/%d") if fecha else ""
            ws.write(row, 3, fecha_str, celda)
            ws.write(row, 4, doc.get("documento_externo", "") or "-", celda)
            ws.write(row, 5, doc.get("tercero_nit", "") or "-", celda)
            ws.write(row, 6, doc.get("tercero_nombre", "") or "-", celda_left)
            ws.write_number(
                row, 7, float(doc.get("valor_documento_raw", 0)), celda_moneda
            )
            row += 1

        # Total General
        ws.merge_range(
            row,
            0,
            row,
            6,
            (
                f"Total General ({len(documentos)} documento"
                f"{'s' if len(documentos) != 1 else ''})"
            ),
            formatos["total_label"],
        )
        ws.write_number(row, 7, total_valor, formatos["total_moneda"])
        ws.set_row(row, 20)
        row += 2

        return row

    # =========================================================================
    # TABLA DE ITEMS (DETALLADO)
    # =========================================================================

    @classmethod
    def _escribir_tabla_items(
        cls, ws, formatos: Dict, row: int, items: List[Dict], total_valor: float
    ) -> int:
        """
        Escribe la tabla de items detallados.
        """
        if not items:
            ws.merge_range(
                row,
                0,
                row,
                LAST_COL_DETALLADO,
                MENSAJE_INFORME_SIN_DATOS,
                formatos["sin_datos"],
            )
            row += 2
            return row

        # Encabezados
        headers = [
            "Tipo Doc.",
            "Número",
            "Fecha",
            "Bodega",
            "Código",
            "Producto",
            "Cantidad",
            "Vlr. Unitario",
            "Vlr. Total",
        ]
        for col, header in enumerate(headers):
            ws.write(row, col, header, formatos["tabla_header"])
        ws.set_row(row, 20)
        row += 1

        # Freeze panes
        ws.freeze_panes(row, 0)

        # Filas de datos
        for idx, item in enumerate(items):
            is_alt = idx % 2 == 1
            celda = formatos["celda_alt"] if is_alt else formatos["celda"]
            celda_left = (
                formatos["celda_left_alt"] if is_alt else formatos["celda_left"]
            )
            celda_bold = (
                formatos["celda_bold_alt"] if is_alt else formatos["celda_bold"]
            )
            celda_moneda = (
                formatos["celda_moneda_alt"] if is_alt else formatos["celda_moneda"]
            )
            celda_cantidad = (
                formatos["celda_cantidad_alt"] if is_alt else formatos["celda_cantidad"]
            )

            ws.write(row, 0, item.get("tipo_documento", ""), celda)
            ws.write(row, 1, item.get("numero", ""), celda_bold)
            fecha = item.get("fecha")
            fecha_str = fecha.strftime("%Y/%m/%d") if fecha else ""
            ws.write(row, 2, fecha_str, celda)
            ws.write(row, 3, item.get("bodega", "") or "-", celda)
            ws.write(row, 4, item.get("producto_codigo", ""), celda_bold)
            ws.write(row, 5, item.get("producto_descripcion", ""), celda_left)

            # TODO: usar valores raw en lugar de parsear strings formateados.
            # Actualmente se parsean strings en formato colombiano (ej: "1.234,56"),
            # lo cual es frágil y puede causar pérdida de precisión.
            # Idealmente el servicio debería exponer cantidad_raw y valor_unitario_raw
            # como Decimal para escribirlos directamente con write_number.

            # Cantidad como número (parsear del string formateado)
            cantidad_str = item.get("cantidad", "0")
            try:
                cantidad_num = float(cantidad_str.replace(".", "").replace(",", "."))
            except (ValueError, AttributeError):
                cantidad_num = 0.0
            ws.write_number(row, 6, cantidad_num, celda_cantidad)
            # Valor unitario
            vlr_unit_str = item.get("valor_unitario", "0")
            try:
                vlr_unit_num = float(vlr_unit_str.replace(".", "").replace(",", "."))
            except (ValueError, AttributeError):
                vlr_unit_num = 0.0
            ws.write_number(row, 7, vlr_unit_num, celda_moneda)
            # Valor total
            ws.write_number(row, 8, float(item.get("valor_total_raw", 0)), celda_moneda)
            row += 1

        # Total General
        ws.merge_range(
            row,
            0,
            row,
            7,
            f"Total General ({len(items)} item{'s' if len(items) != 1 else ''})",
            formatos["total_label"],
        )
        ws.write_number(row, 8, total_valor, formatos["total_moneda"])
        ws.set_row(row, 20)
        row += 2

        return row

    # =========================================================================
    # RESUMEN ESTADÍSTICO
    # =========================================================================

    @classmethod
    def _escribir_resumen_totalizado(
        cls,
        ws,
        formatos: Dict,
        row: int,
        total_docs: int,
        total_entradas: float,
        total_salidas: float,
        total_valor: float,
        pct_entradas: float,
        pct_salidas: float,
    ) -> int:
        """
        Escribe el resumen estadístico del informe totalizado.
        """
        ws.merge_range(row, 0, row, 3, "  Resumen General", formatos["resumen_header"])
        ws.merge_range(row, 4, row, LAST_COL_TOTALIZADO, "", formatos["resumen_header"])
        row += 1

        # Total Documentos
        ws.merge_range(row, 0, row, 2, "Total Documentos", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, total_docs, formatos["resumen_valor"])
        ws.merge_range(
            row, 5, row, LAST_COL_TOTALIZADO, "documentos", formatos["resumen_pct"]
        )
        row += 1

        # Total Entradas
        ws.merge_range(row, 0, row, 2, "Total Entradas", formatos["resumen_label"])
        ws.merge_range(
            row,
            3,
            row,
            4,
            f"{total_entradas:,.0f}".replace(",", "."),
            formatos["resumen_valor"],
        )
        ws.merge_range(
            row,
            5,
            row,
            LAST_COL_TOTALIZADO,
            f"{pct_entradas}%",
            formatos["resumen_pct"],
        )
        row += 1

        # Total Salidas
        ws.merge_range(row, 0, row, 2, "Total Salidas", formatos["resumen_label"])
        ws.merge_range(
            row,
            3,
            row,
            4,
            f"{total_salidas:,.0f}".replace(",", "."),
            formatos["resumen_valor"],
        )
        ws.merge_range(
            row, 5, row, LAST_COL_TOTALIZADO, f"{pct_salidas}%", formatos["resumen_pct"]
        )
        row += 1

        # Valor Total
        ws.merge_range(row, 0, row, 2, "Valor Total", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, total_valor, formatos["resumen_valor_moneda"])
        ws.merge_range(
            row, 5, row, LAST_COL_TOTALIZADO, "suma total", formatos["resumen_pct"]
        )
        row += 2

        return row

    @classmethod
    def _escribir_resumen_detallado(
        cls,
        ws,
        formatos: Dict,
        row: int,
        total_items: int,
        total_entradas: float,
        total_salidas: float,
        total_valor: float,
        pct_entradas: float,
        pct_salidas: float,
    ) -> int:
        """
        Escribe el resumen estadístico del informe detallado.
        """
        ws.merge_range(row, 0, row, 4, "  Resumen General", formatos["resumen_header"])
        ws.merge_range(row, 5, row, LAST_COL_DETALLADO, "", formatos["resumen_header"])
        row += 1

        # Total Items
        ws.merge_range(row, 0, row, 3, "Total Items", formatos["resumen_label"])
        ws.merge_range(row, 4, row, 5, total_items, formatos["resumen_valor"])
        ws.merge_range(
            row, 6, row, LAST_COL_DETALLADO, "líneas", formatos["resumen_pct"]
        )
        row += 1

        # Total Entradas
        ws.merge_range(row, 0, row, 3, "Total Entradas", formatos["resumen_label"])
        ws.merge_range(
            row,
            4,
            row,
            5,
            f"{total_entradas:,.0f}".replace(",", "."),
            formatos["resumen_valor"],
        )
        ws.merge_range(
            row, 6, row, LAST_COL_DETALLADO, f"{pct_entradas}%", formatos["resumen_pct"]
        )
        row += 1

        # Total Salidas
        ws.merge_range(row, 0, row, 3, "Total Salidas", formatos["resumen_label"])
        ws.merge_range(
            row,
            4,
            row,
            5,
            f"{total_salidas:,.0f}".replace(",", "."),
            formatos["resumen_valor"],
        )
        ws.merge_range(
            row, 6, row, LAST_COL_DETALLADO, f"{pct_salidas}%", formatos["resumen_pct"]
        )
        row += 1

        # Valor Total
        ws.merge_range(row, 0, row, 3, "Valor Total", formatos["resumen_label"])
        ws.merge_range(row, 4, row, 5, total_valor, formatos["resumen_valor_moneda"])
        ws.merge_range(
            row, 6, row, LAST_COL_DETALLADO, "suma total", formatos["resumen_pct"]
        )
        row += 2

        return row

    # =========================================================================
    # GRÁFICO DE DONA
    # =========================================================================

    @classmethod
    def _preparar_datos_grafico(
        cls,
        distribucion: List[Dict],
        campo_nombre: str = "tipo",
        campo_cantidad: str = "cantidad",
    ) -> List[Dict]:
        """
        Prepara los datos para el gráfico de dona agrupando los segmentos menos
        representativos en «Otros» cuando hay muchos.
        """
        ordenadas = sorted(
            distribucion,
            key=lambda b: b.get(campo_cantidad, 0),
            reverse=True,
        )

        if len(ordenadas) <= MAX_SEGMENTOS_DONA:
            return ordenadas

        top = ordenadas[: MAX_SEGMENTOS_DONA - 1]
        resto = ordenadas[MAX_SEGMENTOS_DONA - 1 :]

        cantidad_otros = sum(b.get(campo_cantidad, 0) for b in resto)

        top.append(
            {
                campo_nombre: f"Otros ({len(resto)})",
                campo_cantidad: cantidad_otros,
            }
        )

        return top

    @classmethod
    def _insertar_grafico_dona(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        row: int,
        distribucion: List[Dict],
        total: int,
        last_col: int,
        titulo: str,
        unidad: str,
    ) -> int:
        """
        Inserta un gráfico de dona con la distribución por tipo de documento.
        """
        # Título de sección
        chart_section_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 10,
                "font_color": COLOR_AZUL_OSCURO,
                "bottom": 2,
                "bottom_color": COLOR_AZUL_HEADER,
                "bg_color": COLOR_BLANCO,
            }
        )
        ws.merge_range(
            row,
            0,
            row,
            last_col,
            f"  {titulo}",
            chart_section_fmt,
        )
        row += 1

        # Consolidar datos para la dona
        datos_dona = cls._preparar_datos_grafico(distribucion)
        muchos_segmentos = len(distribucion) > MAX_SEGMENTOS_DONA

        # Hoja auxiliar oculta con los datos para el gráfico
        ws_data = workbook.add_worksheet("_ChartData")
        ws_data.hide()

        ws_data.write_string(0, 0, "Tipo")
        ws_data.write_string(0, 1, "Cantidad")

        num_segmentos = len(datos_dona)
        for i, item in enumerate(datos_dona):
            ws_data.write_string(i + 1, 0, item.get("tipo", f"Tipo {i + 1}"))
            ws_data.write_number(i + 1, 1, item.get("cantidad", 0))

        # Crear gráfico de dona
        chart_donut = workbook.add_chart({"type": "doughnut"})
        chart_donut.set_title(
            {
                "name": titulo,
                "name_font": {
                    "name": "Calibri",
                    "size": 11,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
            }
        )
        chart_donut.set_style(10)
        chart_donut.set_size({"width": 520, "height": 360})

        # Colores por segmento
        points = []
        for i in range(num_segmentos):
            paleta = PALETA_CHART[i % len(PALETA_CHART)]
            points.append(
                {
                    "fill": {"color": paleta["fill"]},
                    "border": {"color": paleta["border"]},
                }
            )

        data_labels = {
            "percentage": True,
            "category": not muchos_segmentos,
            "value": False,
            "separator": "\n",
            "font": {
                "name": "Calibri",
                "size": 8,
                "bold": True,
                "color": COLOR_AZUL_OSCURO,
            },
            "position": "best_fit",
        }

        chart_donut.add_series(
            {
                "name": "Distribución",
                "categories": ["_ChartData", 1, 0, num_segmentos, 0],
                "values": ["_ChartData", 1, 1, num_segmentos, 1],
                "points": points,
                "data_labels": data_labels,
            }
        )

        chart_donut.set_legend(
            {
                "position": "right",
                "font": {
                    "name": "Calibri",
                    "size": 9,
                    "color": COLOR_AZUL_OSCURO,
                },
            }
        )
        chart_donut.set_chartarea(
            {
                "border": {"color": COLOR_GRIS_MEDIO, "dash_type": "solid"},
                "fill": {"color": COLOR_BLANCO},
            }
        )
        chart_donut.set_plotarea(
            {
                "border": {"none": True},
                "fill": {"color": COLOR_BLANCO},
            }
        )
        chart_donut.set_rotation(90)

        # Insertar el gráfico
        ws.insert_chart(row, 1, chart_donut, {"x_offset": 10, "y_offset": 5})

        # Avanzar filas para dejar espacio al gráfico
        row += 21

        # Tabla de detalle
        row = cls._escribir_tabla_distribucion(
            workbook, ws, row, distribucion, total, last_col, unidad
        )

        return row

    @classmethod
    def _escribir_tabla_distribucion(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        row: int,
        distribucion: List[Dict],
        total: int,
        last_col: int,
        unidad: str,
    ) -> int:
        """
        Escribe una tabla resumen con tipo, cantidad y % de cada categoría.
        """
        header_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 8,
                "font_color": COLOR_BLANCO,
                "bg_color": COLOR_AZUL_HEADER,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
            }
        )
        nombre_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "align": ALINEACION_CELDA_INFORME,
                "bottom": 1,
                "bottom_color": COLOR_GRIS_MEDIO,
                "left": 1,
                "left_color": COLOR_GRIS_MEDIO,
            }
        )
        cantidad_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "bold": True,
                "num_format": "#,##0",
                "align": ALINEACION_CELDA_INFORME,
                "bottom": 1,
                "bottom_color": COLOR_GRIS_MEDIO,
            }
        )
        pct_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "font_size": 8,
                "font_color": COLOR_GRIS_LABEL,
                "italic": True,
                "num_format": "0.0%",
                "align": ALINEACION_CELDA_INFORME,
                "bottom": 1,
                "bottom_color": COLOR_GRIS_MEDIO,
                "right": 1,
                "right_color": COLOR_GRIS_MEDIO,
            }
        )
        color_fmt_base = {
            "font_name": "Calibri",
            "font_size": 8,
            "align": ALINEACION_CELDA_INFORME,
            "valign": "vcenter",
            "bottom": 1,
            "bottom_color": COLOR_GRIS_MEDIO,
        }

        # Encabezados
        ws.write(row, 1, "", header_fmt)  # color
        ws.merge_range(row, 2, row, 4, "Tipo de Documento", header_fmt)
        ws.merge_range(row, 5, row, 6, "Cantidad", header_fmt)
        ws.merge_range(row, 7, row, last_col, "Participación", header_fmt)
        row += 1

        # Ordenar de mayor a menor
        ordenadas = sorted(
            distribucion,
            key=lambda b: b.get("cantidad", 0),
            reverse=True,
        )

        for i, item in enumerate(ordenadas):
            cant = item.get("cantidad", 0)
            pct = cant / total if total else 0

            # Indicador de color
            paleta = PALETA_CHART[i % len(PALETA_CHART)]
            cf = workbook.add_format(
                {
                    **color_fmt_base,
                    "bg_color": paleta["fill"],
                    "font_color": paleta["fill"],
                }
            )
            ws.write(row, 1, "██", cf)

            ws.merge_range(row, 2, row, 4, item.get("tipo", ""), nombre_fmt)
            ws.merge_range(row, 5, row, 6, cant, cantidad_fmt)
            ws.merge_range(row, 7, row, last_col, pct, pct_fmt)
            row += 1

        row += 1
        return row
