"""
Kardex Consolidado Excel Service
==================================
Genera el informe Excel del Kardex Consolidado para múltiples productos
usando la librería xlsxwriter.

Secciones del Excel generado:
1. Encabezado con datos de empresa y título del informe.
2. Filtros aplicados (periodos, bodegas, tipos de documento, etc.).
3. Tabla de movimientos agrupados por bodega y producto con subtotales.
4. Resumen general (totales de entradas, salidas, saldo final, transacciones).
5. Gráfico de dona: Proporción Entradas vs Salidas (embebido en la hoja principal).

Reutiliza la lógica de cálculo de `KardexConsolidadoService` para mantener
consistencia con el reporte PDF.
"""

# Plantilla xlsxwriter compartida entre informes de inventario.
# pylint: disable=duplicate-code

import logging
from datetime import date, datetime
from io import BytesIO
from typing import Dict, List

import xlsxwriter
from django.http import HttpResponse

from ewoa.core.utils.informe_tabla_alineacion import (
    ALINEACION_CELDA_INFORME,
    MIME_TIPO_EXCEL,
)
from ewoa.inventory.mensajes_informes import MENSAJE_INFORME_SIN_DATOS
from ewoa.inventory.services.kardex_consolidado_service import (
    KardexConsolidadoParamsDTO,
    KardexConsolidadoService,
)

logger = logging.getLogger(__name__)


# =============================================================================
# CONSTANTES DE DISEÑO
# =============================================================================

# Paleta de colores corporativa (consistente con el PDF del Kardex Consolidado)
COLOR_AZUL_OSCURO = "#1E3A5F"
COLOR_AZUL_HEADER = "#2C5F8A"
COLOR_GRIS_CLARO = "#F1F5F9"
COLOR_GRIS_MEDIO = "#E2E8F0"
COLOR_GRIS_LABEL = "#64748B"
COLOR_VERDE = "#059669"
COLOR_ROJO = "#DC2626"
COLOR_NARANJA = "#F97316"
COLOR_BLANCO = "#FFFFFF"
COLOR_FONDO_INFO = "#F8FAFC"

# Anchos de columna (en caracteres) — 13 columnas como el PDF
COL_WIDTH_FECHA = 10
COL_WIDTH_TIPO_DOC = 8
COL_WIDTH_NUMERO = 10
COL_WIDTH_DOC_EXTERNO = 12
COL_WIDTH_CANTIDAD = 12
COL_WIDTH_VALOR = 14
COL_WIDTH_SALDO = 12
COL_WIDTH_PROMEDIO = 14
COL_WIDTH_VALOR_TOTAL = 16

# Número total de columnas del reporte (A..M = 0..12)
TOTAL_COLS = 13
LAST_COL = TOTAL_COLS - 1


# =============================================================================
# SERVICIO PRINCIPAL
# =============================================================================


class KardexConsolidadoExcelService:
    """Servicio para generar el informe Excel del Kardex Consolidado.

    Utiliza xlsxwriter para crear un archivo Excel profesional con:
    - Formatos condicionales y estilos corporativos.
    - Agrupación de movimientos por bodega y producto.
    - Subtotales por producto y totales por bodega.
    - Resumen estadístico general.
    - Gráfico de dona (Entradas vs Salidas) embebido.
    """

    @classmethod
    def export_kardex_consolidado_excel(
        cls,
        request,
        params: KardexConsolidadoParamsDTO,
    ) -> HttpResponse:
        """Exporta el Kardex Consolidado a Excel.

        Reutiliza `KardexConsolidadoService.calcular_datos()` para obtener los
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
        d = KardexConsolidadoService.calcular_datos(request, params)

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})

        # Crear formatos
        formatos = cls._crear_formatos(workbook)

        # Crear hoja principal
        ws = workbook.add_worksheet("Kardex Consolidado")

        # Configurar página
        ws.set_landscape()
        ws.set_paper(1)  # Letter
        ws.set_margins(left=0.3, right=0.3, top=0.4, bottom=0.4)
        ws.hide_gridlines(2)
        ws.set_print_scale(75)

        # Configurar anchos de columna
        # A=Fecha  B=TipoDoc  C=Número  D=DocExterno
        # E=CantEntrada  F=ValorUnit  G=TotalEntrada
        # H=CantSalida  I=ValorUnit  J=TotalSalida
        # K=Saldo  L=Promedio  M=ValorTotal
        ws.set_column(0, 0, COL_WIDTH_FECHA)  # A: Fecha
        ws.set_column(1, 1, COL_WIDTH_TIPO_DOC)  # B: Tipo Doc.
        ws.set_column(2, 2, COL_WIDTH_NUMERO)  # C: Número
        ws.set_column(3, 3, COL_WIDTH_DOC_EXTERNO)  # D: Doc. Externo
        ws.set_column(4, 4, COL_WIDTH_CANTIDAD)  # E: Cant. Entrada
        ws.set_column(5, 5, COL_WIDTH_VALOR)  # F: Valor Unit. E
        ws.set_column(6, 6, COL_WIDTH_VALOR)  # G: Total Entrada
        ws.set_column(7, 7, COL_WIDTH_CANTIDAD)  # H: Cant. Salida
        ws.set_column(8, 8, COL_WIDTH_VALOR)  # I: Valor Unit. S
        ws.set_column(9, 9, COL_WIDTH_VALOR)  # J: Total Salida
        ws.set_column(10, 10, COL_WIDTH_SALDO)  # K: Saldo
        ws.set_column(11, 11, COL_WIDTH_PROMEDIO)  # L: Promedio
        ws.set_column(12, 12, COL_WIDTH_VALOR_TOTAL)  # M: Valor Total

        row = 0

        # =================================================================
        # SECCIÓN 1: ENCABEZADO
        # =================================================================
        row = cls._escribir_encabezado(
            ws, formatos, row, d.empresa, d.fecha_desde, d.fecha_hasta
        )

        # =================================================================
        # SECCIÓN 2: FILTROS APLICADOS
        # =================================================================
        row = cls._escribir_filtros(ws, formatos, row, d.filtros_display)

        # =================================================================
        # SECCIÓN 3: TABLA DE MOVIMIENTOS POR BODEGA Y PRODUCTO
        # =================================================================
        row = cls._escribir_bodegas_productos(ws, formatos, row, d.bodegas_data)

        # =================================================================
        # SECCIÓN 4: RESUMEN GENERAL
        # =================================================================
        row = cls._escribir_resumen(ws, formatos, row, d.totales, d.num_bodegas)

        # =================================================================
        # SECCIÓN 5: GRÁFICO DE DONA
        # =================================================================
        cls._insertar_grafico_dona(
            workbook,
            ws,
            row,
            d.totales["cant_entradas"],
            d.totales["cant_salidas"],
        )

        # --- Cerrar y responder ---
        workbook.close()
        output.seek(0)

        nombre_archivo = (
            f"kardex_consolidado_{d.fecha_desde:%Y%m%d}_{d.fecha_hasta:%Y%m%d}.xlsx"
        )
        logger.info("Excel Kardex Consolidado generado: %s", nombre_archivo)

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
            "fecha_rango": fmt(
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
            # --- Bodega header ---
            "bodega_header": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_CLARO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Producto header ---
            "producto_header": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_FONDO_INFO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "producto_saldo_inicial_label": fmt(
                italic=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_FONDO_INFO,
                align=ALINEACION_CELDA_INFORME,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "producto_saldo_inicial_valor": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_FONDO_INFO,
                align=ALINEACION_CELDA_INFORME,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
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
            "tabla_header_verde": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_VERDE,
                bg_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                text_wrap=True,
                border=1,
                border_color=COLOR_GRIS_MEDIO,
            ),
            "tabla_header_rojo": fmt(
                bold=True,
                font_size=8,
                font_color="#FF6B6B",
                bg_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                text_wrap=True,
                border=1,
                border_color=COLOR_GRIS_MEDIO,
            ),
            # --- Celdas de datos ---
            "celda": fmt(
                font_size=7,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_entrada": fmt(
                font_size=7,
                font_color=COLOR_VERDE,
                bold=True,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_salida": fmt(
                font_size=7,
                font_color=COLOR_ROJO,
                bold=True,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_moneda": fmt(
                font_size=7,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_moneda_verde": fmt(
                font_size=7,
                font_color=COLOR_VERDE,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_moneda_rojo": fmt(
                font_size=7,
                font_color=COLOR_ROJO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_saldo": fmt(
                font_size=7,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_vacia": fmt(
                font_size=7,
                font_color=COLOR_GRIS_LABEL,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Subtotales de producto ---
            "subtotal_label": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_FONDO_INFO,
                align=ALINEACION_CELDA_INFORME,
                top=1,
                top_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "subtotal_entrada": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_VERDE,
                bg_color=COLOR_FONDO_INFO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=1,
                top_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "subtotal_salida": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_ROJO,
                bg_color=COLOR_FONDO_INFO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=1,
                top_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "subtotal_moneda": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_FONDO_INFO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=1,
                top_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "subtotal_moneda_verde": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_VERDE,
                bg_color=COLOR_FONDO_INFO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=1,
                top_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "subtotal_moneda_rojo": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_ROJO,
                bg_color=COLOR_FONDO_INFO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=1,
                top_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "subtotal_saldo": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_FONDO_INFO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=1,
                top_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "subtotal_vacio": fmt(
                bg_color=COLOR_FONDO_INFO,
                top=1,
                top_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Totales de bodega ---
            "bodega_total_label": fmt(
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
            "bodega_total_entrada": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_VERDE,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "bodega_total_salida": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_ROJO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "bodega_total_moneda_verde": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_VERDE,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "bodega_total_moneda_rojo": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_ROJO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "bodega_total_vacio": fmt(
                bg_color=COLOR_GRIS_MEDIO,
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
            "resumen_valor_verde": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_VERDE,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_rojo": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_ROJO,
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
            "resumen_valor_moneda_verde": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_VERDE,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_moneda_rojo": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_ROJO,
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
            # --- Sin movimientos ---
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
        fecha_desde: date,
        fecha_hasta: date,
    ) -> int:
        """
        Escribe el encabezado del reporte con datos de empresa y rango de fechas.
        """
        # Título
        ws.merge_range(row, 0, row, LAST_COL, "Kardex consolidado", formatos["titulo"])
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

        # Rango de fechas
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"Rango de fechas: {fecha_desde:%Y/%m/%d}  —  {fecha_hasta:%Y/%m/%d}",
            formatos["fecha_rango"],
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
            """
            Escribe una fila de filtro (label + valor).
            """
            ws.write(row, 0, label, formatos["filtro_label"])
            ws.merge_range(row, 1, row, LAST_COL, valor, formatos["filtro_valor"])
            return row + 1

        # Periodo
        row = _escribir_filtro(
            ws,
            row,
            "Periodo",
            f'{filtros["fecha_desde"]}  →  {filtros["fecha_hasta"]}',
            formatos,
        )

        # Bodegas
        if filtros.get("bodegas"):
            row = _escribir_filtro(ws, row, "Bodegas", filtros["bodegas"], formatos)

        # Tipos de documento
        if filtros.get("tipos_documento"):
            row = _escribir_filtro(
                ws, row, "Tipos Doc.", filtros["tipos_documento"], formatos
            )

        # Producto específico (si hay)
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
            # Filtros individuales si no hay producto específico
            if filtros.get("grupos"):
                row = _escribir_filtro(ws, row, "Grupo", filtros["grupos"], formatos)
            if filtros.get("subgrupos"):
                row = _escribir_filtro(
                    ws, row, "Subgrupo", filtros["subgrupos"], formatos
                )
            if filtros.get("tipos_inventario"):
                row = _escribir_filtro(
                    ws, row, "Tipo Inv.", filtros["tipos_inventario"], formatos
                )
            if filtros.get("unidades_medida"):
                row = _escribir_filtro(
                    ws, row, "U. Medida", filtros["unidades_medida"], formatos
                )
            if filtros.get("referencia"):
                row = _escribir_filtro(
                    ws, row, "Referencia", filtros["referencia"], formatos
                )

        row += 1  # Línea en blanco
        return row

    # =========================================================================
    # SECCIÓN 3: BODEGAS Y PRODUCTOS (tabla de movimientos)
    # =========================================================================

    @classmethod
    def _escribir_bodegas_productos(
        cls, ws, formatos: Dict, row: int, bodegas_data: List[Dict]
    ) -> int:
        """Escribe la tabla principal de movimientos agrupados por bodega y producto.

        Estructura por bodega:
        - Header de bodega
        - Por cada producto:
            - Header de producto con saldo inicial
            - Encabezados de tabla
            - Filas de movimientos
            - Subtotales del producto
        - Totales de bodega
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

        for idx_bodega, bodega in enumerate(bodegas_data):
            # Separador entre bodegas
            if idx_bodega > 0:
                row += 1

            # === Header de bodega ===
            ws.merge_range(
                row,
                0,
                row,
                LAST_COL,
                f"  {bodega['nombre']}",
                formatos["bodega_header"],
            )
            ws.set_row(row, 22)
            row += 1

            # === Productos de esta bodega ===
            for idx_prod, producto in enumerate(bodega["productos"]):
                # --- Header del producto ---
                row = cls._escribir_producto_header(ws, formatos, row, producto)

                # --- Encabezados de tabla de movimientos ---
                row = cls._escribir_tabla_headers(ws, formatos, row)

                # --- Filas de movimientos ---
                row = cls._escribir_movimientos_producto(ws, formatos, row, producto)

                # --- Subtotales del producto ---
                row = cls._escribir_subtotales_producto(ws, formatos, row, producto)

            # === Totales de la bodega ===
            row = cls._escribir_totales_bodega(ws, formatos, row, bodega)

        row += 1
        return row

    @classmethod
    def _escribir_producto_header(
        cls, ws, formatos: Dict, row: int, producto: Dict
    ) -> int:
        """
        Escribe el encabezado de un producto con su saldo inicial.
        """
        # Nombre del producto
        nombre = f"  {producto['codigo']} - {producto['descripcion']}"
        if producto.get("unidad_medida"):
            nombre += f" ({producto['unidad_medida']})"

        ws.merge_range(row, 0, row, 9, nombre, formatos["producto_header"])
        ws.write(row, 10, "Saldo Inicial:", formatos["producto_saldo_inicial_label"])
        ws.merge_range(
            row,
            11,
            row,
            LAST_COL,
            producto.get("saldo_inicial", "0"),
            formatos["producto_saldo_inicial_valor"],
        )
        row += 1
        return row

    @classmethod
    def _escribir_tabla_headers(cls, ws, formatos: Dict, row: int) -> int:
        """
        Escribe los encabezados de la tabla de movimientos (13 columnas).
        """
        headers = [
            ("Fecha", "tabla_header"),
            ("Tipo Doc.", "tabla_header"),
            ("Número", "tabla_header"),
            ("Doc. Externo", "tabla_header"),
            ("Cant. Entrada", "tabla_header_verde"),
            ("Valor Unit.", "tabla_header_verde"),
            ("Total Entrada", "tabla_header_verde"),
            ("Cant. Salida", "tabla_header_rojo"),
            ("Valor Unit.", "tabla_header_rojo"),
            ("Total Salida", "tabla_header_rojo"),
            ("Saldo", "tabla_header"),
            ("Promedio", "tabla_header"),
            ("Valor Total", "tabla_header"),
        ]

        for col, (header_text, fmt_key) in enumerate(headers):
            ws.write(row, col, header_text, formatos[fmt_key])

        ws.set_row(row, 20)
        row += 1
        return row

    @classmethod
    def _escribir_movimientos_producto(
        cls, ws, formatos: Dict, row: int, producto: Dict
    ) -> int:
        """
        Escribe las filas de movimientos de un producto.
        """
        movimientos = producto.get("movimientos", [])

        if not movimientos:
            ws.merge_range(
                row,
                0,
                row,
                LAST_COL,
                MENSAJE_INFORME_SIN_DATOS,
                formatos["sin_datos"],
            )
            row += 1
            return row

        for mov in movimientos:
            # Fecha
            fecha = mov.get("fecha")
            if fecha:
                if isinstance(fecha, date):
                    fecha_str = fecha.strftime("%Y/%m/%d")
                else:
                    fecha_str = str(fecha)
            else:
                fecha_str = ""
            ws.write(row, 0, fecha_str, formatos["celda"])

            # Tipo documento
            ws.write(row, 1, mov.get("tipo_documento", ""), formatos["celda"])

            # Número
            ws.write(row, 2, mov.get("numero", ""), formatos["celda"])

            # Doc. Externo
            ws.write(row, 3, mov.get("dcto", ""), formatos["celda"])

            # --- Entradas (verde) ---
            cant_e = mov.get("cant_entrada")
            val_u_e = mov.get("valor_unitario_entrada")
            total_e = mov.get("total_entrada")

            if cant_e:
                ws.write(row, 4, cls._parse_numero(cant_e), formatos["celda_entrada"])
            else:
                ws.write(row, 4, "", formatos["celda_vacia"])

            if val_u_e:
                ws.write(
                    row, 5, cls._parse_numero(val_u_e), formatos["celda_moneda_verde"]
                )
            else:
                ws.write(row, 5, "", formatos["celda_vacia"])

            if total_e:
                ws.write(
                    row, 6, cls._parse_numero(total_e), formatos["celda_moneda_verde"]
                )
            else:
                ws.write(row, 6, "", formatos["celda_vacia"])

            # --- Salidas (rojo) ---
            cant_s = mov.get("cant_salida")
            val_u_s = mov.get("valor_unitario_salida")
            total_s = mov.get("total_salida")

            if cant_s:
                ws.write(row, 7, cls._parse_numero(cant_s), formatos["celda_salida"])
            else:
                ws.write(row, 7, "", formatos["celda_vacia"])

            if val_u_s:
                ws.write(
                    row, 8, cls._parse_numero(val_u_s), formatos["celda_moneda_rojo"]
                )
            else:
                ws.write(row, 8, "", formatos["celda_vacia"])

            if total_s:
                ws.write(
                    row, 9, cls._parse_numero(total_s), formatos["celda_moneda_rojo"]
                )
            else:
                ws.write(row, 9, "", formatos["celda_vacia"])

            # --- Saldo, Promedio, Valor Total ---
            ws.write(
                row,
                10,
                cls._parse_numero(mov.get("saldo", "0")),
                formatos["celda_saldo"],
            )
            ws.write(
                row,
                11,
                cls._parse_numero(mov.get("promedio", "0")),
                formatos["celda_moneda"],
            )
            ws.write(
                row,
                12,
                cls._parse_numero(mov.get("valor_total", "0")),
                formatos["celda_moneda"],
            )

            row += 1

        return row

    @classmethod
    def _escribir_subtotales_producto(
        cls, ws, formatos: Dict, row: int, producto: Dict
    ) -> int:
        """
        Escribe la fila de subtotales de un producto.
        """
        ws.merge_range(row, 0, row, 3, "Subtotales:", formatos["subtotal_label"])

        # Cant. Entradas
        ws.write(
            row,
            4,
            cls._parse_numero(producto.get("subtotal_cant_entradas", "0")),
            formatos["subtotal_entrada"],
        )
        # Vacío (valor unitario no tiene subtotal)
        ws.write(row, 5, "", formatos["subtotal_vacio"])
        # Valor Total Entradas
        ws.write(
            row,
            6,
            cls._parse_numero(producto.get("subtotal_valor_entradas", "0")),
            formatos["subtotal_moneda_verde"],
        )

        # Cant. Salidas
        ws.write(
            row,
            7,
            cls._parse_numero(producto.get("subtotal_cant_salidas", "0")),
            formatos["subtotal_salida"],
        )
        # Vacío
        ws.write(row, 8, "", formatos["subtotal_vacio"])
        # Valor Total Salidas
        ws.write(
            row,
            9,
            cls._parse_numero(producto.get("subtotal_valor_salidas", "0")),
            formatos["subtotal_moneda_rojo"],
        )

        # Saldo Final
        ws.write(
            row,
            10,
            cls._parse_numero(producto.get("saldo_final", "0")),
            formatos["subtotal_saldo"],
        )
        # Costo Promedio Final
        ws.write(
            row,
            11,
            cls._parse_numero(producto.get("costo_promedio_final", "0")),
            formatos["subtotal_moneda"],
        )
        # Valor Total Final
        ws.write(
            row,
            12,
            cls._parse_numero(producto.get("valor_total_final", "0")),
            formatos["subtotal_moneda"],
        )

        row += 1
        return row

    @classmethod
    def _escribir_totales_bodega(
        cls, ws, formatos: Dict, row: int, bodega: Dict
    ) -> int:
        """
        Escribe la fila de totales de una bodega.
        """
        ws.merge_range(
            row,
            0,
            row,
            3,
            f"Totales {bodega['nombre']}:",
            formatos["bodega_total_label"],
        )

        # Cant. Entradas
        ws.write(
            row,
            4,
            cls._parse_numero(bodega.get("total_cant_entradas", "0")),
            formatos["bodega_total_entrada"],
        )
        # Vacío (valor unitario)
        ws.write(row, 5, "", formatos["bodega_total_vacio"])
        # Valor Total Entradas
        ws.write(
            row,
            6,
            cls._parse_numero(bodega.get("total_valor_entradas", "0")),
            formatos["bodega_total_moneda_verde"],
        )

        # Cant. Salidas
        ws.write(
            row,
            7,
            cls._parse_numero(bodega.get("total_cant_salidas", "0")),
            formatos["bodega_total_salida"],
        )
        # Vacío
        ws.write(row, 8, "", formatos["bodega_total_vacio"])
        # Valor Total Salidas
        ws.write(
            row,
            9,
            cls._parse_numero(bodega.get("total_valor_salidas", "0")),
            formatos["bodega_total_moneda_rojo"],
        )

        # Vacíos para saldo/promedio/valor total (no aplican a nivel bodega)
        ws.write(row, 10, "", formatos["bodega_total_vacio"])
        ws.write(row, 11, "", formatos["bodega_total_vacio"])
        ws.write(row, 12, "", formatos["bodega_total_vacio"])

        ws.set_row(row, 20)
        row += 1
        return row

    # =========================================================================
    # SECCIÓN 4: RESUMEN GENERAL
    # =========================================================================

    @classmethod
    def _escribir_resumen(
        cls, ws, formatos: Dict, row: int, totales: Dict, num_bodegas: int
    ) -> int:
        """
        Escribe la sección de resumen estadístico general.
        """
        # Header
        ws.merge_range(row, 0, row, 5, "  Resumen General", formatos["resumen_header"])
        ws.merge_range(row, 6, row, LAST_COL, "", formatos["resumen_header"])
        row += 1

        # Total Entradas (cantidad)
        ws.merge_range(
            row, 0, row, 3, "Total Entradas (cantidad)", formatos["resumen_label"]
        )
        ws.merge_range(
            row, 4, row, 5, totales["cant_entradas"], formatos["resumen_valor_verde"]
        )
        pct_e = totales.get("pct_entradas", 0)
        ws.merge_range(
            row, 6, row, LAST_COL, f"{pct_e}% del total", formatos["resumen_pct"]
        )
        row += 1

        # Total Entradas (valor)
        ws.merge_range(
            row, 0, row, 3, "Total Entradas (valor)", formatos["resumen_label"]
        )
        ws.merge_range(
            row,
            4,
            row,
            5,
            totales["valor_entradas"],
            formatos["resumen_valor_moneda_verde"],
        )
        ws.merge_range(row, 6, row, LAST_COL, "", formatos["resumen_pct"])
        row += 1

        # Total Salidas (cantidad)
        ws.merge_range(
            row, 0, row, 3, "Total Salidas (cantidad)", formatos["resumen_label"]
        )
        ws.merge_range(
            row, 4, row, 5, totales["cant_salidas"], formatos["resumen_valor_rojo"]
        )
        pct_s = totales.get("pct_salidas", 0)
        ws.merge_range(
            row, 6, row, LAST_COL, f"{pct_s}% del total", formatos["resumen_pct"]
        )
        row += 1

        # Total Salidas (valor)
        ws.merge_range(
            row, 0, row, 3, "Total Salidas (valor)", formatos["resumen_label"]
        )
        ws.merge_range(
            row,
            4,
            row,
            5,
            totales["valor_salidas"],
            formatos["resumen_valor_moneda_rojo"],
        )
        ws.merge_range(row, 6, row, LAST_COL, "", formatos["resumen_pct"])
        row += 1

        # Saldo Final General
        ws.merge_range(row, 0, row, 3, "Saldo Final General", formatos["resumen_label"])
        ws.merge_range(row, 4, row, 5, totales["cantidad"], formatos["resumen_valor"])
        bodegas_txt = (
            f"{num_bodegas} bodega" if num_bodegas == 1 else f"{num_bodegas} bodegas"
        )
        ws.merge_range(row, 6, row, LAST_COL, bodegas_txt, formatos["resumen_pct"])
        row += 1

        # Valor Total General
        ws.merge_range(row, 0, row, 3, "Valor Total General", formatos["resumen_label"])
        ws.merge_range(
            row,
            4,
            row,
            5,
            totales["costo"],
            formatos["resumen_valor_moneda"],
        )
        ws.merge_range(row, 6, row, LAST_COL, "", formatos["resumen_pct"])
        row += 1

        # Total Transacciones
        ws.merge_range(row, 0, row, 3, "Total Transacciones", formatos["resumen_label"])
        ws.merge_range(
            row,
            4,
            row,
            5,
            totales["transacciones"],
            formatos["resumen_valor_texto"],
        )
        ws.merge_range(row, 6, row, LAST_COL, "movimientos", formatos["resumen_pct"])
        row += 2

        return row

    # =========================================================================
    # SECCIÓN 5: GRÁFICO DE DONA
    # =========================================================================

    @classmethod
    def _insertar_grafico_dona(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        row: int,
        total_entradas: float,
        total_salidas: float,
    ) -> int:
        """Inserta un gráfico de dona (Entradas vs Salidas) directamente en la hoja
        principal del Kardex Consolidado.

        Los datos del gráfico se escriben en una hoja auxiliar oculta
        ("_ChartData") para evitar problemas de renderizado con columnas
        ocultas o nombres de hoja con espacios.

        Returns:
            La fila siguiente después del gráfico.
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
            "  Distribución General de Movimientos: Entradas vs Salidas",
            chart_section_fmt,
        )
        row += 1

        # --- Hoja auxiliar oculta con los datos para el gráfico ---
        ws_data = workbook.add_worksheet("_ChartData")
        ws_data.hide()

        ws_data.write_string(0, 0, "Categoría")
        ws_data.write_string(0, 1, "Valor")
        ws_data.write_string(1, 0, "Entradas")
        ws_data.write_number(1, 1, total_entradas)
        ws_data.write_string(2, 0, "Salidas")
        ws_data.write_number(2, 1, total_salidas)

        # --- Crear gráfico de dona ---
        chart_donut = workbook.add_chart({"type": "doughnut"})
        chart_donut.set_title(
            {
                "name": "Entradas vs Salidas",
                "name_font": {
                    "name": "Calibri",
                    "size": 12,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
            }
        )
        chart_donut.set_style(10)
        chart_donut.set_size({"width": 500, "height": 360})

        chart_donut.add_series(
            {
                "name": "Movimientos",
                "categories": ["_ChartData", 1, 0, 2, 0],
                "values": ["_ChartData", 1, 1, 2, 1],
                "points": [
                    {
                        "fill": {"color": "#10B981"},
                        "border": {"color": "#059669"},
                    },  # Entradas — verde
                    {
                        "fill": {"color": "#FB923C"},
                        "border": {"color": "#F97316"},
                    },  # Salidas — naranja
                ],
                "data_labels": {
                    "percentage": True,
                    "category": True,
                    "value": False,
                    "separator": "\n",
                    "font": {
                        "name": "Calibri",
                        "size": 9,
                        "bold": True,
                        "color": COLOR_AZUL_OSCURO,
                    },
                    "position": "best_fit",
                },
            }
        )

        chart_donut.set_legend(
            {
                "position": "bottom",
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

        # Insertar el gráfico centrado en la zona del reporte (columna 3)
        ws.insert_chart(row, 3, chart_donut, {"x_offset": 10, "y_offset": 5})

        # Avanzar filas para dejar espacio al gráfico (~360px ÷ ~18px/fila)
        row += 21

        return row

    # =========================================================================
    # UTILIDADES
    # =========================================================================

    @staticmethod
    def _parse_numero(valor) -> float:
        """Convierte un valor formateado colombiano (ej: '1.234,56') a float.

        Args:
            valor: String con formato colombiano, float o int.

        Returns:
            Float numérico. Retorna 0.0 si no se puede parsear.
        """
        if valor is None:
            return 0.0
        if isinstance(valor, (int, float)):
            return float(valor)
        if isinstance(valor, str):
            try:
                # Eliminar espacios y símbolo de moneda
                limpio = valor.strip().replace("$", "").strip()
                if not limpio:
                    return 0.0
                # Formato colombiano: punto como separador de miles, coma decimal
                # Verificar si es formato colombiano (tiene coma como decimal)
                if "," in limpio and "." in limpio:
                    # 1.234,56 → 1234.56
                    limpio = limpio.replace(".", "").replace(",", ".")
                elif "," in limpio:
                    # 1234,56 → 1234.56
                    limpio = limpio.replace(",", ".")
                # Si solo tiene puntos, podría ser separador de miles
                # (ej: 1.234) o decimal (ej: 1.23)
                return float(limpio)
            except (ValueError, TypeError):
                return 0.0
        return 0.0
