"""
Kardex Detallado Excel Service
===============================
Genera el informe Excel del Kardex Detallado para un producto específico
usando la librería xlsxwriter.

Secciones del Excel generado:
1. Encabezado con datos de empresa y título del informe.
2. Información del producto (código, descripción, grupo, referencia, IVA).
3. Filtros aplicados (periodos, bodegas, tipos de documento).
4. Tabla de movimientos agrupados por periodo con subtotales.
5. Resumen general (saldo inicial/final, entradas, salidas, variación).
6. Gráfico de dona: Proporción Entradas vs Salidas (embebido en la misma hoja).

Reutiliza la lógica de cálculo de `KardexDetalladoService` para mantener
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

from ewoa.common.utils.meses_utils import nombre_mes_largo
from ewoa.core.utils.informe_tabla_alineacion import (
    ALINEACION_CELDA_INFORME,
    MIME_TIPO_EXCEL,
)
from ewoa.inventory.mensajes_informes import MENSAJE_INFORME_SIN_DATOS
from ewoa.inventory.services.kardex_detallado_service import (
    KardexDetalladoParamsDTO,
    KardexDetalladoService,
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
COLOR_VERDE = "#059669"
COLOR_ROJO = "#DC2626"
COLOR_NARANJA = "#F97316"
COLOR_BLANCO = "#FFFFFF"
COLOR_FONDO_INFO = "#F8FAFC"

# Anchos de columna (en caracteres)
COL_WIDTH_FECHA = 12
COL_WIDTH_NUMERO = 14
COL_WIDTH_DOC_EXTERNO = 15
COL_WIDTH_DESCRIPCION = 35
COL_WIDTH_BODEGA = 8
COL_WIDTH_CANTIDAD = 16
COL_WIDTH_SALDO = 16

# =============================================================================
# SERVICIO PRINCIPAL
# =============================================================================


class KardexDetalladoExcelService:
    """Servicio para generar el informe Excel del Kardex Detallado.

    Utiliza xlsxwriter para crear un archivo Excel profesional con:
    - Formatos condicionales y estilos corporativos.
    - Agrupación de movimientos por periodo.
    - Subtotales automáticos por periodo.
    - Resumen estadístico y distribución por bodega.
    """

    @classmethod
    def export_kardex_detallado_excel(
        cls,
        request,
        params: KardexDetalladoParamsDTO,
    ) -> HttpResponse:
        """Exporta el Kardex Detallado de un producto a Excel.

        Reutiliza `KardexDetalladoService.calcular_datos()` para obtener los
        mismos datos que el PDF, y los presenta en formato Excel.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con parámetros de filtrado.

        Returns:
            HttpResponse con el archivo Excel (.xlsx).

        Raises:
            ValueError: Si el producto no existe.
        """
        # --- Calcular datos (reutilizar lógica centralizada) ---
        d = KardexDetalladoService.calcular_datos(request, params)

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})

        # Crear formatos
        formatos = cls._crear_formatos(workbook)

        # Crear hoja principal
        ws = workbook.add_worksheet("Kardex Detallado")

        # Configurar página
        ws.set_landscape()
        ws.set_paper(1)  # Letter
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        ws.hide_gridlines(2)  # Ocultar líneas de cuadrícula en pantalla e impresión
        ws.set_print_scale(85)

        # Configurar anchos de columna
        # Columnas: A=Fecha, B=Número, C=Doc.Externo, D=Descripción,
        #           E=Bodega Ori, F=Bodega Des, G=Entradas, H=Salidas, I=Saldo
        ws.set_column(0, 0, COL_WIDTH_FECHA)
        ws.set_column(1, 1, COL_WIDTH_NUMERO)
        ws.set_column(2, 2, COL_WIDTH_DOC_EXTERNO)
        ws.set_column(3, 3, COL_WIDTH_DESCRIPCION)
        ws.set_column(4, 4, COL_WIDTH_BODEGA)
        ws.set_column(5, 5, COL_WIDTH_BODEGA)
        ws.set_column(6, 6, COL_WIDTH_CANTIDAD)
        ws.set_column(7, 7, COL_WIDTH_CANTIDAD)
        ws.set_column(8, 8, COL_WIDTH_SALDO)

        row = 0

        # =====================================================================
        # SECCIÓN 1: ENCABEZADO
        # =====================================================================
        row = cls._escribir_encabezado(ws, formatos, row, d.empresa)

        # =====================================================================
        # SECCIÓN 2: INFORMACIÓN DEL PRODUCTO
        # =====================================================================
        row = cls._escribir_info_producto(
            ws,
            formatos,
            row,
            d.producto,
            d.tarifa_iva,
            d.saldo_inicial,
            d.saldo_final_periodo,
        )

        # =====================================================================
        # SECCIÓN 3: FILTROS APLICADOS
        # =====================================================================
        row = cls._escribir_filtros(ws, formatos, row, d.filtros)

        # =====================================================================
        # SECCIÓN 4: TABLA DE MOVIMIENTOS
        # =====================================================================
        row = cls._escribir_movimientos(ws, formatos, row, d.periodos)

        # =====================================================================
        # SECCIÓN 5: RESUMEN GENERAL
        # =====================================================================
        row = cls._escribir_resumen(
            ws,
            formatos,
            row,
            d.saldo_inicial,
            d.saldo_final,
            d.total_entradas,
            d.total_salidas,
            d.total_transacciones,
            d.pct_entradas,
            d.pct_salidas,
            d.variacion,
            d.pct_variacion,
            d.num_periodos,
        )

        # =====================================================================
        # SECCIÓN 6: GRÁFICO DE DONA (embebido en la hoja principal)
        # =====================================================================
        cls._insertar_grafico_dona(
            workbook,
            ws,
            formatos,
            row,
            d.total_entradas,
            d.total_salidas,
        )

        # --- Cerrar y responder ---
        workbook.close()
        output.seek(0)

        codigo_producto = getattr(d.producto, "codigo", "sin_codigo")
        nombre_archivo = (
            f"kardex_detallado_{codigo_producto}_{date.today():%Y%m%d}.xlsx"
        )
        logger.info(f"Excel Kardex Detallado generado: {nombre_archivo}")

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
            "fecha_generacion": fmt(
                italic=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
            ),
            # --- Info producto ---
            "seccion_header": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
                bottom=1,
                bottom_color=COLOR_AZUL_OSCURO,
            ),
            "label": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_FONDO_INFO,
            ),
            "valor": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
            ),
            "valor_numero": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
            ),
            # --- Tabla de movimientos ---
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
            "periodo_header": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                left=1,
                right=1,
                left_color=COLOR_GRIS_MEDIO,
                right_color=COLOR_GRIS_MEDIO,
            ),
            "celda": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_desc": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_entrada": fmt(
                font_size=8,
                font_color=COLOR_VERDE,
                bold=True,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_salida": fmt(
                font_size=8,
                font_color=COLOR_ROJO,
                bold=True,
                num_format="-#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_saldo": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_vacia": fmt(
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Subtotales de periodo ---
            "subtotal_label": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_GRIS_LABEL,
            ),
            "subtotal_entrada": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_VERDE,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_GRIS_LABEL,
            ),
            "subtotal_salida": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_ROJO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="-#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_GRIS_LABEL,
            ),
            "subtotal_vacio": fmt(
                bg_color=COLOR_GRIS_MEDIO,
                top=2,
                top_color=COLOR_GRIS_LABEL,
            ),
            # --- Totales generales ---
            "total_label": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
            ),
            "total_entrada": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_VERDE,
                bg_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                border=1,
                border_color=COLOR_AZUL_OSCURO,
            ),
            "total_salida": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_NARANJA,
                bg_color=COLOR_AZUL_OSCURO,
                num_format="-#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                border=1,
                border_color=COLOR_AZUL_OSCURO,
            ),
            "total_saldo": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                border=1,
                border_color=COLOR_AZUL_OSCURO,
            ),
            "total_vacio": fmt(
                bg_color=COLOR_AZUL_OSCURO,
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
    def _escribir_encabezado(cls, ws, formatos: Dict, row: int, empresa: Dict) -> int:
        """
        Escribe el encabezado del reporte con datos de empresa.
        """
        # Título
        ws.merge_range(row, 0, row, 8, "Kardex detallado", formatos["titulo"])
        row += 1

        # Empresa
        razon_social = empresa.get("razon_social", "N/A")
        nit = empresa.get("nit", "N/A")
        ws.merge_range(
            row, 0, row, 8, f"{razon_social}  •  NIT: {nit}", formatos["subtitulo"]
        )
        row += 1

        # Fecha de generación
        fecha_gen = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ws.merge_range(
            row,
            0,
            row,
            8,
            f"Fecha de generación: {fecha_gen}",
            formatos["fecha_generacion"],
        )
        row += 2  # Línea en blanco

        return row

    # =========================================================================
    # SECCIÓN 2: INFORMACIÓN DEL PRODUCTO
    # =========================================================================

    @classmethod
    def _escribir_info_producto(
        cls,
        ws,
        formatos: Dict,
        row: int,
        producto,
        tarifa_iva: float,
        saldo_inicial: float,
        saldo_final_periodo: float,
    ) -> int:
        """
        Escribe la sección de información del producto.
        """
        # Header de sección
        ws.merge_range(
            row, 0, row, 8, "  Información del Producto", formatos["seccion_header"]
        )
        row += 1

        # Fila 1: Producto | Grupo | Saldo Inicial
        ws.write(row, 0, "Producto", formatos["label"])
        ws.merge_range(
            row,
            1,
            row,
            3,
            f"{producto.codigo} - {producto.descripcion}",
            formatos["valor"],
        )
        ws.write(row, 4, "Grupo", formatos["label"])
        ws.write(
            row,
            5,
            producto.grupo.descripcion if producto.grupo else "-",
            formatos["valor"],
        )
        ws.write(row, 6, "Saldo Inicial", formatos["label"])
        ws.merge_range(row, 7, row, 8, saldo_inicial, formatos["valor_numero"])
        row += 1

        # Fila 2: Referencia | Tarifa IVA | Saldo Final
        ws.write(row, 0, "Referencia", formatos["label"])
        ws.merge_range(row, 1, row, 3, producto.referencia or "-", formatos["valor"])
        ws.write(row, 4, "Tarifa IVA", formatos["label"])
        tarifa_display = (
            int(tarifa_iva) if tarifa_iva == int(tarifa_iva) else round(tarifa_iva, 2)
        )
        ws.write(row, 5, f"{tarifa_display}%", formatos["valor"])
        ws.write(row, 6, "Saldo Final", formatos["label"])
        ws.merge_range(row, 7, row, 8, saldo_final_periodo, formatos["valor_numero"])
        row += 2  # Línea en blanco

        return row

    # =========================================================================
    # SECCIÓN 3: FILTROS APLICADOS
    # =========================================================================

    @classmethod
    def _escribir_filtros(cls, ws, formatos: Dict, row: int, filtros: Dict) -> int:
        """
        Escribe los filtros aplicados al reporte.
        """
        ws.merge_range(
            row, 0, row, 8, "  Filtros Aplicados", formatos["seccion_header"]
        )
        row += 1

        # Periodo
        periodo_texto = f'{filtros["periodo_desde"]}  →  {filtros["periodo_hasta"]}'
        ws.write(row, 0, "Periodo", formatos["label"])
        ws.merge_range(row, 1, row, 8, periodo_texto, formatos["valor"])
        row += 1

        # Bodegas
        bodegas_texto = (
            ", ".join(filtros["bodegas_nombres"])
            if filtros["bodegas_nombres"]
            else "Todas"
        )
        ws.write(row, 0, "Bodegas", formatos["label"])
        ws.merge_range(row, 1, row, 8, bodegas_texto, formatos["valor"])
        row += 1

        # Tipos de documento
        tipos_texto = (
            ", ".join(filtros["tipos_documento_nombres"])
            if filtros["tipos_documento_nombres"]
            else "Todos"
        )
        ws.write(row, 0, "Tipos Doc.", formatos["label"])
        ws.merge_range(row, 1, row, 8, tipos_texto, formatos["valor"])
        row += 2  # Línea en blanco

        return row

    # =========================================================================
    # SECCIÓN 4: TABLA DE MOVIMIENTOS
    # =========================================================================

    @classmethod
    def _escribir_movimientos(
        cls, ws, formatos: Dict, row: int, periodos: List[Dict]
    ) -> int:
        """Escribe la tabla principal de movimientos agrupados por periodo.

        Incluye encabezados, filas de movimiento y subtotales por periodo.
        """
        # --- Encabezados de tabla ---
        headers = [
            "Fecha",
            "Número",
            "Doc. Externo",
            "Descripción",
            "Origen",
            "Destino",
            "Entradas",
            "Salidas",
            "Saldo",
        ]
        for col, header in enumerate(headers):
            ws.write(row, col, header, formatos["tabla_header"])
        ws.set_row(row, 22)  # Altura de fila del header
        row += 1

        # Fila de referencia para freeze panes (fijar encabezado de tabla)
        ws.freeze_panes(row, 0)

        if not periodos:
            ws.merge_range(
                row,
                0,
                row,
                8,
                MENSAJE_INFORME_SIN_DATOS,
                formatos["sin_datos"],
            )
            row += 2
            return row

        # --- Movimientos por periodo ---
        gran_total_entradas = 0.0
        gran_total_salidas = 0.0

        for idx_periodo, periodo in enumerate(periodos):
            anio = periodo["anio"]
            mes = periodo["mes"]
            movimientos = periodo["movimientos"]
            total_entradas_periodo = periodo["total_entradas"]
            total_salidas_periodo = periodo["total_salidas"]

            # Separador entre periodos
            if idx_periodo > 0:
                row += 1  # Línea en blanco como separador visual

            # Header de periodo
            nombre_periodo = (
                f"  Periodo: {nombre_mes_largo(mes)} {anio}  ({mes:02d}/{anio})"
            )
            ws.merge_range(row, 0, row, 8, nombre_periodo, formatos["periodo_header"])
            ws.set_row(row, 20)
            row += 1

            if not movimientos:
                ws.merge_range(
                    row,
                    0,
                    row,
                    8,
                    MENSAJE_INFORME_SIN_DATOS,
                    formatos["sin_datos"],
                )
                row += 1
            else:
                # Filas de movimientos
                for mov in movimientos:
                    # Fecha
                    ws.write(row, 0, mov["fecha"], formatos["celda"])
                    # Número (consecutivo)
                    ws.write(row, 1, mov["consecutivo"], formatos["celda"])
                    # Doc. Externo
                    ws.write(row, 2, mov["numero_documento"] or "-", formatos["celda"])
                    # Descripción
                    ws.write(row, 3, mov["descripcion"], formatos["celda_desc"])
                    # Bodega Origen
                    if mov.get("mostrar_origen") and mov["bodega_origen"]:
                        ws.write(row, 4, mov["bodega_origen"], formatos["celda"])
                    else:
                        ws.write(row, 4, "", formatos["celda_vacia"])
                    # Bodega Destino
                    if mov.get("mostrar_destino") and mov["bodega_destino"]:
                        ws.write(row, 5, mov["bodega_destino"], formatos["celda"])
                    else:
                        ws.write(row, 5, "", formatos["celda_vacia"])
                    # Entrada
                    if mov["entrada"] is not None and mov["entrada"]:
                        ws.write_number(
                            row, 6, mov["entrada"], formatos["celda_entrada"]
                        )
                    else:
                        ws.write(row, 6, "", formatos["celda_vacia"])
                    # Salida
                    if mov["salida"] is not None and mov["salida"]:
                        ws.write_number(row, 7, mov["salida"], formatos["celda_salida"])
                    else:
                        ws.write(row, 7, "", formatos["celda_vacia"])
                    # Saldo
                    ws.write_number(row, 8, mov["saldo"], formatos["celda_saldo"])

                    row += 1

            # --- Subtotal del periodo ---
            ws.merge_range(
                row, 0, row, 5, "Subtotal periodo →", formatos["subtotal_label"]
            )
            ws.write_number(
                row, 6, total_entradas_periodo, formatos["subtotal_entrada"]
            )
            ws.write_number(row, 7, total_salidas_periodo, formatos["subtotal_salida"])
            ws.write(row, 8, "", formatos["subtotal_vacio"])
            row += 1

            gran_total_entradas += total_entradas_periodo
            gran_total_salidas += total_salidas_periodo

        # --- Totales generales ---
        row += 1

        # Obtener saldo del último movimiento registrado
        ultimo_saldo = 0.0
        for p in reversed(periodos):
            if p["movimientos"]:
                ultimo_saldo = p["movimientos"][-1]["saldo"]
                break

        ws.merge_range(row, 0, row, 5, "Total general", formatos["total_label"])
        ws.write_number(row, 6, gran_total_entradas, formatos["total_entrada"])
        ws.write_number(row, 7, gran_total_salidas, formatos["total_salida"])
        ws.write_number(row, 8, ultimo_saldo, formatos["total_saldo"])
        ws.set_row(row, 22)
        row += 2

        return row

    # =========================================================================
    # SECCIÓN 5: RESUMEN GENERAL
    # =========================================================================

    @classmethod
    def _escribir_resumen(
        cls,
        ws,
        formatos: Dict,
        row: int,
        saldo_inicial: float,
        saldo_final: float,
        total_entradas: float,
        total_salidas: float,
        total_transacciones: int,
        pct_entradas: float,
        pct_salidas: float,
        variacion: float,
        pct_variacion: float,
        num_periodos: int,
    ) -> int:
        """
        Escribe la sección de resumen estadístico.
        """
        # Header
        ws.merge_range(
            row, 0, row, 4, "  Resumen Estadístico", formatos["resumen_header"]
        )
        ws.merge_range(row, 5, row, 8, "", formatos["resumen_header"])
        row += 1

        # Saldo Inicial
        ws.merge_range(row, 0, row, 2, "Saldo Inicial", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, saldo_inicial, formatos["resumen_valor"])
        ws.merge_range(row, 5, row, 8, "", formatos["resumen_pct"])
        row += 1

        # Total Entradas
        ws.merge_range(row, 0, row, 2, "Total Entradas", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, total_entradas, formatos["resumen_valor_verde"])
        ws.merge_range(
            row,
            5,
            row,
            8,
            f"{pct_entradas}% del total de movimientos",
            formatos["resumen_pct"],
        )
        row += 1

        # Total Salidas
        ws.merge_range(row, 0, row, 2, "Total Salidas", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, total_salidas, formatos["resumen_valor_rojo"])
        ws.merge_range(
            row,
            5,
            row,
            8,
            f"{pct_salidas}% del total de movimientos",
            formatos["resumen_pct"],
        )
        row += 1

        # Saldo Final
        ws.merge_range(row, 0, row, 2, "Saldo Final", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, saldo_final, formatos["resumen_valor"])
        pct_fmt = f"+{pct_variacion}%" if variacion >= 0 else f"{pct_variacion}%"
        ws.merge_range(row, 5, row, 8, f"Variación: {pct_fmt}", formatos["resumen_pct"])
        row += 1

        # Variación
        ws.merge_range(row, 0, row, 2, "Variación de Saldo", formatos["resumen_label"])
        fmt_variacion = (
            formatos["resumen_valor_verde"]
            if variacion >= 0
            else formatos["resumen_valor_rojo"]
        )
        ws.merge_range(row, 3, row, 4, variacion, fmt_variacion)
        ws.merge_range(
            row, 5, row, 8, "Saldo Final - Saldo Inicial", formatos["resumen_pct"]
        )
        row += 1

        # Transacciones
        ws.merge_range(row, 0, row, 2, "Total Transacciones", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, total_transacciones, formatos["resumen_valor"])
        ws.merge_range(
            row,
            5,
            row,
            8,
            f"{num_periodos} periodo(s) analizados",
            formatos["resumen_pct"],
        )
        row += 2

        return row

    # =========================================================================
    # SECCIÓN 6: GRÁFICO DE DONA (embebido en la hoja principal)
    # =========================================================================

    @classmethod
    def _insertar_grafico_dona(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        formatos: Dict,
        row: int,
        total_entradas: float,
        total_salidas: float,
    ) -> int:
        """Inserta un gráfico de dona (Entradas vs Salidas) directamente en la hoja
        principal del Kardex Detallado.

        Los datos del gráfico se escriben en una hoja auxiliar oculta
        ("_ChartData") para evitar problemas de renderizado con columnas
        ocultas o nombres de hoja con espacios. El usuario solo ve la hoja
        principal con el gráfico embebido.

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
            8,
            "  Proporción de Movimientos: Entradas vs Salidas",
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
        chart_donut.set_size({"width": 480, "height": 340})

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

        # Insertar el gráfico centrado en las columnas del reporte (col 2)
        ws.insert_chart(row, 2, chart_donut, {"x_offset": 10, "y_offset": 5})

        # Avanzar filas para dejar espacio al gráfico (~340px ÷ ~18px/fila)
        row += 20

        return row
