"""
Saldos Resumido Excel Service
================================
Genera el informe Excel de Saldos Resumidos de inventario usando xlsxwriter.

Secciones del Excel generado:
1. Encabezado con datos de empresa y título del informe.
2. Filtros aplicados (periodo, bodegas, producto, grupos, etc.).
3. Tabla de saldos consolidados por bodega con total general.
4. Resumen general (total cantidad, valor inventario, total bodegas).
5. Gráfico de dona por bodega (embebido en la hoja principal).

Reutiliza la lógica de cálculo de `SaldosResumidoService` para mantener
consistencia con el reporte PDF.
"""

# Plantilla xlsxwriter compartida entre informes de inventario.
# pylint: disable=duplicate-code

import logging
from datetime import datetime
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
from ewoa.inventory.services.saldos_resumido_service import (
    SaldosResumidoParamsDTO,
    SaldosResumidoService,
)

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
COLOR_BLANCO = "#FFFFFF"
COLOR_FONDO_INFO = "#F8FAFC"

# Paleta gráficos — ver ewoa.core.constants.informe_chart_colors

# Anchos de columna (en caracteres) — 4 columnas como el PDF
COL_WIDTH_CODIGO = 14
COL_WIDTH_BODEGA = 42
COL_WIDTH_CANTIDAD = 20
COL_WIDTH_COSTO_TOTAL = 24

# Número total de columnas del reporte (A..D = 0..3)
TOTAL_COLS = 4
LAST_COL = TOTAL_COLS - 1


# =============================================================================
# SERVICIO PRINCIPAL
# =============================================================================


class SaldosResumidoExcelService:
    """Servicio para generar el informe Excel de Saldos Resumidos.

    Utiliza xlsxwriter para crear un archivo Excel profesional con:
    - Formatos condicionales y estilos corporativos.
    - Tabla de saldos consolidados por bodega.
    - Resumen general con tarjetas de métricas.
    - Gráfico de dona: Distribución del inventario por bodega.
    """

    @classmethod
    def export_saldos_resumido_excel(
        cls,
        request,
        params: SaldosResumidoParamsDTO,
    ) -> HttpResponse:
        """Exporta el informe de Saldos Resumidos a Excel.

        Reutiliza `SaldosResumidoService.calcular_datos()` para obtener los
        mismos datos que el PDF, y los presenta en formato Excel.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con parámetros de filtrado.

        Returns:
            HttpResponse con el archivo Excel (.xlsx).

        Raises:
            ValueError: Si no se encuentran bodegas o datos válidos.
        """
        # --- Calcular datos (reutilizar lógica centralizada) ---
        d = SaldosResumidoService.calcular_datos(request, params)

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})

        # Crear formatos
        formatos = cls._crear_formatos(workbook)

        # Crear hoja principal
        ws = workbook.add_worksheet("Saldos Resumido")

        # Configurar página (portrait como el PDF)
        ws.set_portrait()
        ws.set_paper(1)  # Letter
        ws.set_margins(left=0.5, right=0.5, top=0.5, bottom=0.5)
        ws.hide_gridlines(2)
        ws.set_print_scale(90)

        # Configurar anchos de columna
        # A=Código  B=Bodega  C=Cantidad  D=Costo Total
        ws.set_column(0, 0, COL_WIDTH_CODIGO)
        ws.set_column(1, 1, COL_WIDTH_BODEGA)
        ws.set_column(2, 2, COL_WIDTH_CANTIDAD)
        ws.set_column(3, 3, COL_WIDTH_COSTO_TOTAL)

        row = 0

        # =================================================================
        # SECCIÓN 1: ENCABEZADO
        # =================================================================
        row = cls._escribir_encabezado(
            ws,
            formatos,
            row,
            d.empresa,
            d.periodo_anio,
            d.periodo_mes,
            d.periodo_hasta_anio,
            d.periodo_hasta_mes,
        )

        # =================================================================
        # SECCIÓN 2: FILTROS APLICADOS
        # =================================================================
        row = cls._escribir_filtros(ws, formatos, row, d.filtros_display)

        # =================================================================
        # SECCIÓN 3: TABLA DE SALDOS POR BODEGA
        # =================================================================
        row = cls._escribir_tabla_bodegas(
            ws,
            formatos,
            row,
            d.bodegas_data,
            d.total_cantidad,
            d.total_costo,
        )

        # =================================================================
        # SECCIÓN 4: RESUMEN GENERAL
        # =================================================================
        row = cls._escribir_resumen(
            ws,
            formatos,
            row,
            d.total_cantidad,
            d.total_costo,
            d.num_bodegas,
        )

        # =================================================================
        # SECCIÓN 5: GRÁFICO DE DONA — Distribución por Bodega
        # =================================================================
        if len(d.bodegas_data) > 1:
            cls._insertar_grafico_dona(
                workbook, ws, row, d.bodegas_data, d.total_cantidad
            )

        # --- Cerrar y responder ---
        workbook.close()
        output.seek(0)

        nombre_archivo = f"saldos_resumido_{d.fecha_corte:%Y%m%d}.xlsx"
        logger.info("Excel Saldos Resumido generado: %s", nombre_archivo)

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
    def _crear_formatos(cls, workbook: xlsxwriter.Workbook) -> Dict:
        """Crea todos los formatos reutilizables del libro Excel.

        Returns:
            Diccionario con todos los formatos nombrados.
        """
        base = {"font_name": "Calibri"}

        def fmt(**kwargs):
            props = {**base, **kwargs}
            return workbook.add_format(props)

        return {
            # --- Encabezado ---
            "titulo": fmt(
                bold=True,
                font_size=16,
                font_color=COLOR_AZUL_OSCURO,
                bottom=2,
                bottom_color=COLOR_AZUL_HEADER,
            ),
            "subtitulo": fmt(
                bold=True,
                font_size=11,
                font_color=COLOR_AZUL_HEADER,
            ),
            "periodo_label": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_OSCURO,
            ),
            "fecha_generacion": fmt(
                italic=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
            ),
            # --- Secciones ---
            "seccion_header": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
                bottom=1,
                bottom_color=COLOR_AZUL_OSCURO,
            ),
            # --- Filtros ---
            "filtro_label": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_FONDO_INFO,
            ),
            "filtro_valor": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
            ),
            # --- Tabla encabezados ---
            "tabla_header": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                text_wrap=True,
                border=1,
                border_color=COLOR_GRIS_MEDIO,
            ),
            # --- Celdas de datos ---
            "celda_codigo": fmt(
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_bodega": fmt(
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_cantidad": fmt(
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_moneda": fmt(
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Total general ---
            "total_label": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "total_cantidad": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "total_moneda": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Resumen ---
            "resumen_header": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
                bottom=1,
                bottom_color=COLOR_AZUL_OSCURO,
            ),
            "resumen_label": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_GRIS_CLARO,
                left=1,
                left_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_moneda": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_texto": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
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
    # SECCIÓN 1: ENCABEZADO
    # =========================================================================

    @classmethod
    def _escribir_encabezado(
        cls,
        ws,
        formatos: Dict,
        row: int,
        empresa: Dict,
        periodo_anio: int,
        periodo_mes: int,
        periodo_hasta_anio: int,
        periodo_hasta_mes: int,
    ) -> int:
        """
        Escribe el encabezado del reporte con datos de empresa y periodo.
        """
        # Título
        ws.merge_range(row, 0, row, LAST_COL, "Saldos resumido", formatos["titulo"])
        row += 1

        # Empresa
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

        # Periodo
        periodo_desde_str = f"{periodo_anio}/{periodo_mes:02d}"
        periodo_hasta_str = f"{periodo_hasta_anio}/{periodo_hasta_mes:02d}"
        if periodo_desde_str == periodo_hasta_str:
            periodo_texto = f"Periodo: {periodo_desde_str}"
        else:
            periodo_texto = f"Periodo: {periodo_desde_str}  —  {periodo_hasta_str}"

        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            periodo_texto,
            formatos["periodo_label"],
        )
        row += 1

        # Fecha de generación
        fecha_gen = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"Fecha de generación: {fecha_gen}",
            formatos["fecha_generacion"],
        )
        row += 2  # Línea en blanco

        return row

    # =========================================================================
    # SECCIÓN 2: FILTROS APLICADOS
    # =========================================================================

    @classmethod
    def _escribir_filtros(cls, ws, formatos: Dict, row: int, filtros: Dict) -> int:
        """
        Escribe los filtros aplicados al reporte.
        """
        # Verificar si hay algún filtro para mostrar
        tiene_filtros = any(
            [
                filtros.get("bodegas"),
                filtros.get("producto_nombre"),
                filtros.get("referencia"),
                filtros.get("grupos"),
                filtros.get("subgrupos"),
                filtros.get("tipos_inventario"),
                filtros.get("unidades_medida"),
            ]
        )

        if not tiene_filtros:
            return row

        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            "  Filtros Aplicados",
            formatos["seccion_header"],
        )
        row += 1

        def _escribir_filtro(ws, row, label, valor, formatos):
            ws.write(row, 0, label, formatos["filtro_label"])
            ws.merge_range(row, 1, row, LAST_COL, valor, formatos["filtro_valor"])
            return row + 1

        # Bodegas
        bodegas_nombres = filtros.get("bodegas_nombres", [])
        if bodegas_nombres:
            bodegas_str = ", ".join(bodegas_nombres)
            row = _escribir_filtro(ws, row, "Bodegas", bodegas_str, formatos)

        # Producto específico
        if filtros.get("producto_nombre"):
            producto_info = filtros["producto_nombre"]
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
                producto_info += f"  ({' | '.join(detalles)})"
            row = _escribir_filtro(ws, row, "Producto", producto_info, formatos)
        else:
            # Filtros individuales
            grupos_nombres = filtros.get("grupos_nombres", [])
            if grupos_nombres:
                row = _escribir_filtro(
                    ws, row, "Grupos", ", ".join(grupos_nombres), formatos
                )
            subgrupos_nombres = filtros.get("subgrupos_nombres", [])
            if subgrupos_nombres:
                row = _escribir_filtro(
                    ws, row, "Subgrupos", ", ".join(subgrupos_nombres), formatos
                )
            tipos_inv_nombres = filtros.get("tipos_inventario_nombres", [])
            if tipos_inv_nombres:
                row = _escribir_filtro(
                    ws, row, "Tipos Inv.", ", ".join(tipos_inv_nombres), formatos
                )
            unidades_nombres = filtros.get("unidades_medida_nombres", [])
            if unidades_nombres:
                row = _escribir_filtro(
                    ws, row, "U. Medida", ", ".join(unidades_nombres), formatos
                )
            if filtros.get("referencia"):
                row = _escribir_filtro(
                    ws, row, "Referencia", filtros["referencia"], formatos
                )

        row += 1  # Línea en blanco
        return row

    # =========================================================================
    # SECCIÓN 3: TABLA DE SALDOS POR BODEGA
    # =========================================================================

    @classmethod
    def _escribir_tabla_bodegas(
        cls,
        ws,
        formatos: Dict,
        row: int,
        bodegas_data: List[Dict],
        total_cantidad: float,
        total_costo: float,
    ) -> int:
        """Escribe la tabla de saldos consolidados por bodega con total general.

        Estructura:
        - Encabezados de tabla
        - Filas de bodegas (código, descripción, cantidad, costo total)
        - Total general
        """
        if not bodegas_data:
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

        # === Encabezados de tabla ===
        headers = ["Código", "Bodega", "Cantidad", "Costo Total"]
        for col, header in enumerate(headers):
            ws.write(row, col, header, formatos["tabla_header"])
        ws.set_row(row, 22)
        row += 1

        # Freeze panes
        ws.freeze_panes(row, 0)

        # === Filas de bodegas ===
        for bodega in bodegas_data:
            ws.write(row, 0, bodega.get("codigo", ""), formatos["celda_codigo"])
            ws.write(row, 1, bodega.get("descripcion", ""), formatos["celda_bodega"])
            ws.write_number(
                row,
                2,
                float(bodega.get("cantidad", 0)),
                formatos["celda_cantidad"],
            )
            ws.write_number(
                row,
                3,
                float(bodega.get("valor_historico", 0)),
                formatos["celda_moneda"],
            )
            row += 1

        # === Total General ===
        ws.merge_range(row, 0, row, 1, "Total General", formatos["total_label"])
        ws.write_number(row, 2, total_cantidad, formatos["total_cantidad"])
        ws.write_number(row, 3, total_costo, formatos["total_moneda"])
        ws.set_row(row, 22)
        row += 2

        return row

    # =========================================================================
    # SECCIÓN 4: RESUMEN GENERAL
    # =========================================================================

    @classmethod
    def _escribir_resumen(
        cls,
        ws,
        formatos: Dict,
        row: int,
        total_cantidad: float,
        total_costo: float,
        total_bodegas: int,
    ) -> int:
        """
        Escribe la sección de resumen estadístico.
        """
        # Header
        ws.merge_range(row, 0, row, 1, "  Resumen General", formatos["resumen_header"])
        ws.merge_range(row, 2, row, LAST_COL, "", formatos["resumen_header"])
        row += 1

        # Total Cantidad
        ws.write(row, 0, "Total Cantidad", formatos["resumen_label"])
        ws.write_number(row, 1, total_cantidad, formatos["resumen_valor"])
        ws.write(row, 2, "unidades", formatos["resumen_pct"])
        ws.write(row, 3, "", formatos["resumen_pct"])
        row += 1

        # Valor Total Inventario
        ws.write(row, 0, "Valor Total Inventario", formatos["resumen_label"])
        ws.write_number(row, 1, total_costo, formatos["resumen_valor_moneda"])
        bodegas_txt = (
            f"{total_bodegas} bodega"
            if total_bodegas == 1
            else f"{total_bodegas} bodegas"
        )
        ws.write(row, 2, bodegas_txt, formatos["resumen_pct"])
        ws.write(row, 3, "", formatos["resumen_pct"])
        row += 1

        # Total Bodegas
        ws.write(row, 0, "Total Bodegas", formatos["resumen_label"])
        ws.write_number(row, 1, total_bodegas, formatos["resumen_valor_texto"])
        ws.write(row, 2, "con saldo", formatos["resumen_pct"])
        ws.write(row, 3, "", formatos["resumen_pct"])
        row += 2

        return row

    # =========================================================================
    # SECCIÓN 5: GRÁFICO DE DONA — Distribución por Bodega
    # =========================================================================

    # Umbral máximo de segmentos visibles en la dona.
    # Si hay más bodegas, las menos representativas se agrupan en "Otros".
    MAX_SEGMENTOS_DONA = 6

    @classmethod
    def _preparar_datos_grafico(
        cls,
        bodegas_data: List[Dict],
        campo_nombre: str = "descripcion",
        campo_cantidad: str = "cantidad",
    ) -> List[Dict]:
        """Prepara los datos para el gráfico de dona agrupando las bodegas menos
        representativas en un segmento «Otros» cuando el total de bodegas supera
        ``MAX_SEGMENTOS_DONA``.

        Lógica:
        1. Ordena las bodegas de mayor a menor cantidad.
        2. Si hay más de ``MAX_SEGMENTOS_DONA``, toma los primeros
           ``MAX_SEGMENTOS_DONA - 1`` y agrupa el resto como «Otros».
        3. Si no, devuelve la lista ordenada sin cambios.

        Args:
            bodegas_data: Lista original con datos por bodega.
            campo_nombre: Clave del nombre de bodega en cada dict.
            campo_cantidad: Clave de la cantidad en cada dict.

        Returns:
            Lista consolidada lista para el gráfico.
        """
        # Ordenar de mayor a menor
        ordenadas = sorted(
            bodegas_data,
            key=lambda b: float(b.get(campo_cantidad, 0)),
            reverse=True,
        )

        if len(ordenadas) <= cls.MAX_SEGMENTOS_DONA:
            return ordenadas

        top = ordenadas[: cls.MAX_SEGMENTOS_DONA - 1]
        resto = ordenadas[cls.MAX_SEGMENTOS_DONA - 1 :]

        cantidad_otros = sum(float(b.get(campo_cantidad, 0)) for b in resto)
        valor_otros = sum(float(b.get("valor_historico", 0)) for b in resto)

        top.append(
            {
                campo_nombre: f"Otros ({len(resto)})",
                campo_cantidad: cantidad_otros,
                "valor_historico": valor_otros,
            }
        )

        return top

    @classmethod
    def _insertar_grafico_dona(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        row: int,
        bodegas_data: List[Dict],
        total_cantidad: float,
    ) -> int:
        """Inserta un gráfico de dona con la distribución del inventario por bodega,
        directamente en la hoja principal.

        Mejoras de legibilidad:
        - Cuando hay muchas bodegas (> MAX_SEGMENTOS_DONA) se agrupan las
          menores en «Otros» para que la dona no se sature.
        - Si la cantidad de segmentos es alta se omiten las etiquetas de
          categoría sobre la dona y se deja solo el porcentaje; la leyenda
          lateral identifica cada color.
        - Debajo del gráfico se añade una tabla de detalle con nombre,
          cantidad y porcentaje de **todas** las bodegas originales, para
          que el dato completo siempre sea accesible.

        Args:
            workbook: Workbook de xlsxwriter.
            ws: Worksheet principal.
            row: Fila actual.
            bodegas_data: Lista de dicts con datos de bodegas.
            total_cantidad: Total general de cantidad.

        Returns:
            La fila siguiente después del gráfico y la tabla de detalle.
        """
        # --- Título de sección ---
        chart_section_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 11,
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
            LAST_COL,
            "  Distribución del Inventario por Bodega",
            chart_section_fmt,
        )
        row += 1

        # --- Consolidar datos para la dona ---
        datos_dona = cls._preparar_datos_grafico(
            bodegas_data, campo_nombre="descripcion", campo_cantidad="cantidad"
        )
        muchos_segmentos = len(bodegas_data) > cls.MAX_SEGMENTOS_DONA

        # --- Hoja auxiliar oculta con los datos para el gráfico ---
        ws_data = workbook.add_worksheet("_ChartData")
        ws_data.hide()

        ws_data.write_string(0, 0, "Bodega")
        ws_data.write_string(0, 1, "Cantidad")

        num_segmentos = len(datos_dona)
        for i, bodega in enumerate(datos_dona):
            ws_data.write_string(i + 1, 0, bodega.get("descripcion", f"Bodega {i + 1}"))
            ws_data.write_number(i + 1, 1, float(bodega.get("cantidad", 0)))

        # --- Crear gráfico de dona ---
        chart_donut = workbook.add_chart({"type": "doughnut"})
        chart_donut.set_title(
            {
                "name": "Distribución por Bodega",
                "name_font": {
                    "name": "Calibri",
                    "size": 12,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
            }
        )
        chart_donut.set_style(10)
        chart_donut.set_size({"width": 480, "height": 380})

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

        # Cuando hay muchos segmentos se omite el nombre de categoría
        # sobre la dona para evitar superposición; la leyenda basta.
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
                "name": "Inventario",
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

        # Insertar el gráfico centrado
        ws.insert_chart(row, 0, chart_donut, {"x_offset": 30, "y_offset": 5})

        # Avanzar filas para dejar espacio al gráfico (~380px ÷ ~18px/fila)
        row += 22

        # -----------------------------------------------------------------
        # TABLA DE DETALLE — todas las bodegas originales (sin agrupar)
        # -----------------------------------------------------------------
        row = cls._escribir_tabla_distribucion(
            workbook,
            ws,
            row,
            bodegas_data,
            total_cantidad,
            campo_nombre="descripcion",
            campo_cantidad="cantidad",
        )

        return row

    @classmethod
    def _escribir_tabla_distribucion(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        row: int,
        distribucion: List[Dict],
        total: float,
        campo_nombre: str = "descripcion",
        campo_cantidad: str = "cantidad",
    ) -> int:
        """Escribe una tabla resumen con nombre, cantidad y % de cada bodega.

        Se muestra **siempre** con todas las bodegas originales (sin agrupar) para que
        el usuario tenga el dato exacto aunque el gráfico haya consolidado algunas en
        «Otros».
        """
        # Formatos de la tabla
        header_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 9,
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
                "font_size": 9,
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
                "font_size": 9,
                "font_color": COLOR_AZUL_OSCURO,
                "bold": True,
                "num_format": "#,##0.00",
                "align": ALINEACION_CELDA_INFORME,
                "bottom": 1,
                "bottom_color": COLOR_GRIS_MEDIO,
            }
        )
        pct_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "font_size": 9,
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
            "font_size": 9,
            "align": ALINEACION_CELDA_INFORME,
            "valign": "vcenter",
            "bottom": 1,
            "bottom_color": COLOR_GRIS_MEDIO,
        }

        # Pre-crear formatos por cada color de la paleta para reutilizar
        color_formats = {}
        for i, paleta in enumerate(PALETA_CHART):
            color_formats[i] = workbook.add_format(
                {
                    **color_fmt_base,
                    "bg_color": paleta["fill"],
                    "font_color": paleta["fill"],
                }
            )

        # Encabezados
        ws.write(row, 0, "", header_fmt)  # color
        ws.write(row, 1, "Bodega", header_fmt)
        ws.write(row, 2, "Cantidad", header_fmt)
        ws.write(row, 3, "Participación", header_fmt)
        row += 1

        # Ordenar de mayor a menor
        ordenadas = sorted(
            distribucion,
            key=lambda b: float(b.get(campo_cantidad, 0)),
            reverse=True,
        )

        for i, bodega in enumerate(ordenadas):
            cant = float(bodega.get(campo_cantidad, 0))
            pct = cant / total if total else 0

            # Usar formato pre-creado (reutilizar según índice de paleta)
            paleta_idx = i % len(PALETA_CHART)
            cf = color_formats[paleta_idx]
            ws.write(row, 0, "██", cf)

            ws.write(row, 1, bodega.get(campo_nombre, ""), nombre_fmt)
            ws.write_number(row, 2, cant, cantidad_fmt)
            ws.write_number(row, 3, pct, pct_fmt)
            row += 1

        row += 1  # Espacio después de la tabla
        return row
