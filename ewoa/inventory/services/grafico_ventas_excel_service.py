"""
Gráfico de Ventas Excel Service
=================================
Genera el informe Excel de Gráfico de Ventas usando xlsxwriter.

Secciones del Excel generado:
1. Encabezado con datos de empresa y título del informe.
2. Filtros aplicados (fechas, agrupación, dato graficado, tipo de gráfico, serie).
3. Tabla de datos del gráfico (categoría, valor) con filas alternas.
4. Total general.
5. Resumen estadístico (total, promedio, máximo, mínimo, registros).
6. Gráfico nativo de Excel (barras o líneas según tipo_grafico del parámetro).

Principios de diseño (SOLID / DRY / SoC):
- Este servicio se encarga **exclusivamente** de la presentación Excel.
- Toda la lógica de negocio (query, cálculos, DTOs, nombres descriptivos,
  datos de empresa) se obtiene mediante
  ``GraficoVentasService.obtener_contexto_exportacion``, que es el mismo
  método que usa el PDF.  Esto garantiza consistencia entre ambos formatos.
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
from ewoa.inventory.services.grafico_ventas_service import (
    GraficoVentasParamsDTO,
    GraficoVentasService,
)

logger = logging.getLogger(__name__)

# =============================================================================
# CONSTANTES DE DISEÑO
# =============================================================================

# Paleta de colores corporativa
COLOR_AZUL_OSCURO = "#1E3A5F"
COLOR_AZUL_HEADER = "#2C5F8A"
COLOR_GRIS_CLARO = "#F1F5F9"
COLOR_GRIS_MEDIO = "#E2E8F0"
COLOR_GRIS_LABEL = "#64748B"
COLOR_VERDE = "#059669"
COLOR_ROJO = "#DC2626"
COLOR_BLANCO = "#FFFFFF"
COLOR_FONDO_INFO = "#F8FAFC"

# Paleta de colores para el gráfico de barras/líneas (dashboard Oceanic)
# Ver ewoa.core.constants.informe_chart_colors (INFORME_CHART_PALETTE_EXCEL)

# Anchos de columna — Tabla: Categoría | Valor
COL_WIDTH_CATEGORIA = 40
COL_WIDTH_VALOR = 22

# El reporte tiene 2 columnas de datos
TOTAL_COLS = 2
LAST_COL = TOTAL_COLS - 1

# Umbral máximo de categorías a mostrar en el gráfico nativo
MAX_CATEGORIAS_CHART = 30


# =============================================================================
# SERVICIO PRINCIPAL
# =============================================================================


class GraficoVentasExcelService:
    """Servicio para generar el informe Excel de Gráfico de Ventas.

    Utiliza xlsxwriter para crear un archivo Excel profesional con:
    - Tabla de datos del gráfico con categoría y valor.
    - Resumen estadístico (total, promedio, máximo, mínimo).
    - Gráfico nativo de Excel (barras o líneas según tipo_grafico).
    """

    # =========================================================================
    # MÉTODO PRINCIPAL
    # =========================================================================

    @classmethod
    def generar_excel(
        cls,
        request,
        params: GraficoVentasParamsDTO,
    ) -> HttpResponse:
        """Genera el Excel del informe de Gráfico de Ventas.

        Obtiene todos los datos calculados y nombres descriptivos del servicio
        principal (``GraficoVentasService.obtener_contexto_exportacion``) y se
        limita a construir el workbook Excel con formatos, tabla, resumen y
        gráfico nativo.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado.

        Returns:
            HttpResponse con el archivo Excel (.xlsx).

        Raises:
            ValueError: Si los parámetros son inválidos o no hay datos.
        """
        # --- Obtener contexto completo (lógica centralizada, compartida con PDF) ---
        ctx = GraficoVentasService.obtener_contexto_exportacion(request, params)

        labels = ctx["labels"]
        valores = ctx["valores"]
        resumen = ctx["resumen"]
        empresa = ctx["empresa"]
        fecha_desde = ctx["fecha_desde"]
        fecha_hasta = ctx["fecha_hasta"]
        nombre_agrupacion = ctx["nombre_agrupacion"]
        nombre_dato = ctx["nombre_dato"]
        nombre_serie = ctx["nombre_serie"]

        logger.info(
            "Generando Excel Gráfico de Ventas desde %s hasta %s, "
            "agrupación: %s, dato: %s, tipo_grafico: %s",
            fecha_desde,
            fecha_hasta,
            params.agrupacion,
            params.dato_graficar,
            params.tipo_grafico,
        )

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        formatos = cls._crear_formatos(workbook, params.dato_graficar)

        ws = workbook.add_worksheet("Gráfico de Ventas")
        ws.set_landscape()
        ws.set_paper(1)  # Letter
        ws.set_margins(left=0.3, right=0.3, top=0.4, bottom=0.4)
        ws.hide_gridlines(2)
        ws.set_print_scale(85)

        # Configurar anchos de columna
        ws.set_column(0, 0, COL_WIDTH_CATEGORIA)
        ws.set_column(1, 1, COL_WIDTH_VALOR)

        row = 0

        # Sección 1: Encabezado
        row = cls._escribir_encabezado(
            ws,
            formatos,
            row,
            empresa,
            fecha_desde,
            fecha_hasta,
            nombre_agrupacion,
            nombre_dato,
        )

        # Sección 2: Filtros
        row = cls._escribir_filtros(
            ws,
            formatos,
            row,
            params,
            nombre_agrupacion,
            nombre_dato,
            nombre_serie,
        )

        # Sección 3: Tabla de datos
        row = cls._escribir_tabla_datos(
            ws,
            formatos,
            row,
            labels,
            valores,
            resumen,
            params.dato_graficar,
        )

        # Sección 4: Resumen estadístico
        row = cls._escribir_resumen(ws, formatos, row, resumen, params.dato_graficar)

        # Sección 5: Gráfico nativo de Excel
        cls._insertar_grafico(
            workbook,
            ws,
            row,
            labels,
            valores,
            params.tipo_grafico,
            nombre_agrupacion,
            nombre_dato,
        )

        # --- Cerrar y responder ---
        workbook.close()
        output.seek(0)

        nombre_archivo = (
            f"grafico_ventas_{fecha_desde:%Y%m%d}_{fecha_hasta:%Y%m%d}.xlsx"
        )
        logger.info("Excel Gráfico de Ventas generado: %s", nombre_archivo)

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
    def _crear_formatos(cls, workbook: xlsxwriter.Workbook, dato_graficar: str) -> Dict:
        """
        Crea todos los formatos reutilizables del libro Excel.
        """
        base = {"font_name": "Calibri"}
        es_moneda = dato_graficar == "valor"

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
            "info_label": fmt(
                italic=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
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
            "celda_left": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_valor": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00" if es_moneda else "#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Fila alterna ---
            "celda_left_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_valor_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00" if es_moneda else "#,##0.00",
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
            "total_valor": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="$ #,##0.00" if es_moneda else "#,##0.00",
                align=ALINEACION_CELDA_INFORME,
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
                num_format="$ #,##0.00" if es_moneda else "#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_entero": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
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
    # ENCABEZADO
    # =========================================================================

    @classmethod
    def _escribir_encabezado(
        cls,
        ws,
        formatos: Dict,
        row: int,
        empresa: Dict,
        fecha_desde: date,
        fecha_hasta: date,
        nombre_agrupacion: str,
        nombre_dato: str,
    ) -> int:
        """
        Escribe el encabezado del reporte.
        """
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            "INFORME GRÁFICO DE VENTAS",
            formatos["titulo"],
        )
        row += 1

        razon_social = empresa.get("razon_social", "N/A")
        nit = empresa.get("nit", "N/A")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"{razon_social}  •  NIT: {nit}",
            formatos["subtitulo"],
        )
        row += 1

        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"Rango de fechas: {fecha_desde:%Y/%m/%d} — {fecha_hasta:%Y/%m/%d}",
            formatos["fecha_rango"],
        )
        row += 1

        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"Agrupación: {nombre_agrupacion}  •  Dato: {nombre_dato}",
            formatos["info_label"],
        )
        row += 1

        fecha_gen = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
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
        cls,
        ws,
        formatos: Dict,
        row: int,
        params: GraficoVentasParamsDTO,
        nombre_agrupacion: str,
        nombre_dato: str,
        nombre_serie: str,
    ) -> int:
        """
        Escribe los filtros aplicados al reporte.
        """
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            "  Filtros Aplicados",
            formatos["seccion_header"],
        )
        row += 1

        def _filtro(ws, row, label, valor):
            ws.write(row, 0, label, formatos["filtro_label"])
            ws.write(row, 1, str(valor), formatos["filtro_valor"])
            return row + 1

        row = _filtro(ws, row, "Agrupación", nombre_agrupacion)
        row = _filtro(ws, row, "Dato graficado", nombre_dato)
        row = _filtro(
            ws,
            row,
            "Tipo de gráfico",
            "Barras" if params.tipo_grafico == "barras" else "Lineal",
        )
        row = _filtro(ws, row, "Serie", nombre_serie)
        row = _filtro(
            ws,
            row,
            "Impuestos",
            "Incluidos" if params.incluir_impuestos else "No incluidos",
        )

        if params.documentos_ids:
            row = _filtro(
                ws,
                row,
                "Documentos",
                f"{len(params.documentos_ids)} tipo(s) seleccionado(s)",
            )

        row += 1
        return row

    # =========================================================================
    # TABLA DE DATOS
    # =========================================================================

    @classmethod
    def _escribir_tabla_datos(
        cls,
        ws,
        formatos: Dict,
        row: int,
        labels: List[str],
        valores: List[float],
        resumen: Dict,
        dato_graficar: str,
    ) -> int:
        """
        Escribe la tabla de datos del gráfico.
        """
        if not labels:
            ws.merge_range(
                row,
                0,
                row,
                LAST_COL,
                MENSAJE_INFORME_SIN_DATOS,
                formatos["sin_datos"],
            )
            row += 2
            return row

        # Encabezados
        nombre_col_valor = "Valor ($)" if dato_graficar == "valor" else "Cantidad"
        headers = ["Categoría", nombre_col_valor]
        for col, header in enumerate(headers):
            ws.write(row, col, header, formatos["tabla_header"])
        ws.set_row(row, 20)
        row += 1

        # Freeze panes
        ws.freeze_panes(row, 0)

        # Filas de datos
        for idx, (label, valor) in enumerate(zip(labels, valores)):
            is_alt = idx % 2 == 1
            celda_left = (
                formatos["celda_left_alt"] if is_alt else formatos["celda_left"]
            )
            celda_valor = (
                formatos["celda_valor_alt"] if is_alt else formatos["celda_valor"]
            )

            ws.write(row, 0, label, celda_left)
            ws.write_number(row, 1, float(valor), celda_valor)
            row += 1

        # Total General
        n = len(labels)
        total = resumen.get("total", 0)
        ws.write(
            row,
            0,
            f"Total General ({n} registro{'s' if n != 1 else ''})",
            formatos["total_label"],
        )
        ws.write_number(row, 1, float(total), formatos["total_valor"])
        ws.set_row(row, 20)
        row += 2

        return row

    # =========================================================================
    # RESUMEN ESTADÍSTICO
    # =========================================================================

    @classmethod
    def _escribir_resumen(
        cls,
        ws,
        formatos: Dict,
        row: int,
        resumen: Dict,
        dato_graficar: str,
    ) -> int:
        """
        Escribe el resumen estadístico del informe.
        """
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            "  Resumen Estadístico",
            formatos["resumen_header"],
        )
        row += 1

        unidad = "($)" if dato_graficar == "valor" else "(uds)"

        # Total
        ws.write(row, 0, f"Total {unidad}", formatos["resumen_label"])
        ws.write_number(
            row, 1, float(resumen.get("total", 0)), formatos["resumen_valor"]
        )
        row += 1

        # Promedio
        ws.write(row, 0, f"Promedio {unidad}", formatos["resumen_label"])
        ws.write_number(
            row, 1, float(resumen.get("promedio", 0)), formatos["resumen_valor"]
        )
        row += 1

        # Máximo
        ws.write(row, 0, f"Máximo {unidad}", formatos["resumen_label"])
        ws.write_number(
            row, 1, float(resumen.get("maximo", 0)), formatos["resumen_valor"]
        )
        row += 1

        # Mínimo
        ws.write(row, 0, f"Mínimo {unidad}", formatos["resumen_label"])
        ws.write_number(
            row, 1, float(resumen.get("minimo", 0)), formatos["resumen_valor"]
        )
        row += 1

        # Cantidad de registros
        ws.write(row, 0, "Registros", formatos["resumen_label"])
        ws.write_number(
            row,
            1,
            resumen.get("cantidad_registros", 0),
            formatos["resumen_valor_entero"],
        )
        row += 2

        return row

    # =========================================================================
    # GRÁFICO NATIVO DE EXCEL (barras o líneas)
    # =========================================================================

    @classmethod
    def _insertar_grafico(
        cls,
        workbook,
        ws,
        row: int,
        labels: List[str],
        valores: List[float],
        tipo_grafico: str,
        nombre_agrupacion: str,
        nombre_dato: str,
    ) -> int:
        """Inserta un gráfico nativo de Excel (barras o líneas) con los datos.

        Para conjuntos grandes de datos (> MAX_CATEGORIAS_CHART), se truncan las
        categorías en el gráfico para mantener legibilidad, pero la tabla de datos
        siempre es completa.
        """
        if not labels or not valores:
            return row

        # --- Título de la sección ---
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
        tipo_label = "Barras" if tipo_grafico == "barras" else "Lineal"
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"  Gráfico {tipo_label}: {nombre_dato} {nombre_agrupacion}",
            chart_section_fmt,
        )
        row += 1

        # --- Datos auxiliares en hoja oculta ---
        # Limitar categorías en el gráfico para legibilidad
        chart_labels = labels[:MAX_CATEGORIAS_CHART]
        chart_valores = valores[:MAX_CATEGORIAS_CHART]
        truncado = len(labels) > MAX_CATEGORIAS_CHART

        ws_data = workbook.add_worksheet("_ChartData")
        ws_data.hide()

        ws_data.write_string(0, 0, "Categoría")
        ws_data.write_string(0, 1, "Valor")

        num_puntos = len(chart_labels)
        for i, (label, valor) in enumerate(zip(chart_labels, chart_valores)):
            ws_data.write_string(i + 1, 0, label)
            ws_data.write_number(i + 1, 1, float(valor))

        # --- Tipo de gráfico xlsxwriter ---
        if tipo_grafico == "barras":
            chart_type = "column"
        else:
            chart_type = "line"

        chart = workbook.add_chart({"type": chart_type})

        # Título del gráfico
        titulo_chart = f"{nombre_dato} {nombre_agrupacion}"
        if truncado:
            titulo_chart += f" (Top {MAX_CATEGORIAS_CHART})"

        chart.set_title(
            {
                "name": titulo_chart,
                "name_font": {
                    "name": "Calibri",
                    "size": 11,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
            }
        )

        # Serie de datos
        serie_config = {
            "name": nombre_dato,
            "categories": ["_ChartData", 1, 0, num_puntos, 0],
            "values": ["_ChartData", 1, 1, num_puntos, 1],
            "data_labels": {
                "value": num_puntos <= 15,  # Solo mostrar labels si hay pocos datos
                "font": {
                    "name": "Calibri",
                    "size": 7,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
                "num_format": "$ #,##0" if nombre_dato.startswith("Valor") else "#,##0",
            },
        }

        if tipo_grafico == "barras":
            serie_config["points"] = [
                {"fill": {"color": PALETA_CHART[i % len(PALETA_CHART)]["fill"]}}
                for i in range(num_puntos)
            ]
            serie_config["border"] = {"color": PALETA_CHART[0]["border"]}
            serie_config["gap"] = 80
        else:
            # Estilo de línea
            serie_config["line"] = {
                "color": PALETA_CHART[0]["fill"],
                "width": 2.5,
            }
            serie_config["marker"] = {
                "type": "circle",
                "size": 6,
                "fill": {"color": COLOR_BLANCO},
                "border": {"color": PALETA_CHART[0]["border"], "width": 2},
            }

        chart.add_series(serie_config)

        # Configuración de ejes
        chart.set_x_axis(
            {
                "name": nombre_agrupacion,
                "name_font": {
                    "name": "Calibri",
                    "size": 9,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
                "num_font": {
                    "name": "Calibri",
                    "size": 8,
                    "color": COLOR_GRIS_LABEL,
                    "rotation": -45 if num_puntos > 8 else 0,
                },
                "major_gridlines": {"visible": False},
            }
        )

        chart.set_y_axis(
            {
                "name": nombre_dato,
                "name_font": {
                    "name": "Calibri",
                    "size": 9,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
                "num_font": {
                    "name": "Calibri",
                    "size": 8,
                    "color": COLOR_GRIS_LABEL,
                },
                "num_format": "$ #,##0" if nombre_dato.startswith("Valor") else "#,##0",
                "major_gridlines": {
                    "visible": True,
                    "line": {"color": COLOR_GRIS_MEDIO, "dash_type": "dash"},
                },
            }
        )

        # Estilo general del gráfico
        chart.set_style(10)
        chart.set_size({"width": 720, "height": 420})
        chart.set_legend({"none": True})
        chart.set_chartarea(
            {
                "border": {"color": COLOR_GRIS_MEDIO, "dash_type": "solid"},
                "fill": {"color": COLOR_BLANCO},
            }
        )
        chart.set_plotarea(
            {
                "border": {"none": True},
                "fill": {"color": COLOR_BLANCO},
            }
        )

        # Insertar gráfico
        ws.insert_chart(row, 0, chart, {"x_offset": 10, "y_offset": 5})

        # Reservar espacio (~24 filas para un gráfico de 420px)
        row += 25

        # Nota si se truncaron datos
        if truncado:
            nota_fmt = workbook.add_format(
                {
                    "font_name": "Calibri",
                    "italic": True,
                    "font_size": 8,
                    "font_color": COLOR_GRIS_LABEL,
                }
            )
            ws.merge_range(
                row,
                0,
                row,
                LAST_COL,
                f"Nota: El gráfico muestra las primeras {MAX_CATEGORIAS_CHART} "
                f"categorías de {len(labels)} totales. La tabla de datos es completa.",
                nota_fmt,
            )
            row += 1

        row += 1
        return row
