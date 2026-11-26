"""
Kardex Consolidado Service
==========================
Genera el informe PDF del Kardex Consolidado para múltiples productos.

Este servicio proporciona:
- Exportación de movimientos de inventario de múltiples productos a PDF.
- Organización de datos por bodega y producto.
- Cálculo de totales, saldos y costos promedio.
- Estadísticas de entradas/salidas por bodega.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Dict, List, Optional

from django.db.models import Q
from django.http import FileResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import DocumentoItem, SaldoProducto
from ewoa.inventory.models.productos import Grupo, Producto, Subgrupo, TipoDeInventario
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.date_utils import validar_rango_fechas
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)


# =============================================================================
# DATACLASSES: Estructuras de datos tipadas (DTOs)
# =============================================================================


@dataclass
class MovimientoKardexDTO:
    """
    Representa un movimiento individual en el Kardex (Data Transfer Object).

    Attributes:
        fecha: Fecha del movimiento.
        tipo_documento: Código del tipo de documento.
        tipo_documento_desc: Descripción del tipo de documento.
        numero: Número del documento.
        dcto: Documento externo asociado.
        cant_entrada: Cantidad de entrada (None si es salida).
        valor_unitario_entrada: Valor unitario de entrada.
        total_entrada: Valor total de entrada.
        cant_salida: Cantidad de salida (None si es entrada).
        valor_unitario_salida: Valor unitario de salida.
        total_salida: Valor total de salida.
        saldo: Saldo después del movimiento.
        promedio: Costo promedio ponderado después del movimiento.
        valor_total: Valor total del inventario después del movimiento.
    """

    fecha: date
    tipo_documento: str
    tipo_documento_desc: str
    numero: str
    dcto: str
    cant_entrada: Optional[str] = None
    valor_unitario_entrada: Optional[str] = None
    total_entrada: Optional[str] = None
    cant_salida: Optional[str] = None
    valor_unitario_salida: Optional[str] = None
    total_salida: Optional[str] = None
    saldo: str = ""
    promedio: str = ""
    valor_total: str = ""

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {
            "fecha": self.fecha,
            "tipo_documento": self.tipo_documento,
            "tipo_documento_desc": self.tipo_documento_desc,
            "numero": self.numero,
            "dcto": self.dcto,
            "cant_entrada": self.cant_entrada,
            "valor_unitario_entrada": self.valor_unitario_entrada,
            "total_entrada": self.total_entrada,
            "cant_salida": self.cant_salida,
            "valor_unitario_salida": self.valor_unitario_salida,
            "total_salida": self.total_salida,
            "saldo": self.saldo,
            "promedio": self.promedio,
            "valor_total": self.valor_total,
        }


@dataclass
class TotalesMovimientoDTO:
    """
    Acumuladores de totales de movimientos (Data Transfer Object).

    Attributes:
        cant_e: Cantidad total de entradas.
        valor_e: Valor total de entradas.
        cant_s: Cantidad total de salidas.
        valor_s: Valor total de salidas.
    """

    cant_e: Decimal = field(default_factory=lambda: Decimal("0"))
    valor_e: Decimal = field(default_factory=lambda: Decimal("0"))
    cant_s: Decimal = field(default_factory=lambda: Decimal("0"))
    valor_s: Decimal = field(default_factory=lambda: Decimal("0"))


@dataclass
class ProductoInfoDTO:
    """
    Información completa de un producto para los filtros del reporte (Data Transfer Object).

    Attributes:
        nombre: Código y descripción del producto.
        grupo: Descripción del grupo.
        subgrupo: Descripción del subgrupo.
        tipo_inventario: Descripción del tipo de inventario.
        unidad_medida: Descripción de la unidad de medida.
        referencia: Referencia del producto.
    """

    nombre: Optional[str] = None
    grupo: Optional[str] = None
    subgrupo: Optional[str] = None
    tipo_inventario: Optional[str] = None
    unidad_medida: Optional[str] = None
    referencia: Optional[str] = None


@dataclass
class KardexConsolidadoParamsDTO:
    """
    Parámetros de entrada para generar el Kardex Consolidado (Data Transfer Object).

    Attributes:
        fecha_desde: Fecha inicial en formato 'YYYY-MM-DD'.
        fecha_hasta: Fecha final en formato 'YYYY-MM-DD'.
        bodegas_ids: Lista de IDs de bodegas a incluir.
        producto_id: ID de producto específico (opcional).
        grupos_ids: Lista de IDs de grupos (opcional).
        subgrupos_ids: Lista de IDs de subgrupos (opcional).
        tipos_inventarios_ids: Lista de IDs de tipos de inventario (opcional).
        tipos_documento_ids: Lista de IDs de tipos de documento (opcional).
        unidades_medida_ids: Lista de IDs de unidades de medida (opcional).
        referencia: Texto de referencia para filtrar (opcional).
        incluir_sin_existencias: Si True, incluye productos sin saldo.
    """

    fecha_desde: str
    fecha_hasta: str
    bodegas_ids: List[int]
    producto_id: Optional[int] = None
    grupos_ids: Optional[List[int]] = None
    subgrupos_ids: Optional[List[int]] = None
    tipos_inventarios_ids: Optional[List[int]] = None
    tipos_documento_ids: Optional[List[int]] = None
    unidades_medida_ids: Optional[List[int]] = None
    referencia: Optional[str] = None
    incluir_sin_existencias: bool = False


@dataclass
class KardexConsolidadoDatosDTO:
    """
    Datos calculados del Kardex Consolidado, compartidos entre exportadores (PDF, Excel).

    Centraliza toda la lógica de cálculo para evitar duplicación entre formatos
    de exportación (DRY). Cada exportador solo se encarga de la presentación.
    """

    bodegas_data: List[Dict]
    totales: Dict
    filtros_display: Dict
    empresa: Dict
    fecha_desde: date
    fecha_hasta: date
    num_bodegas: int
    bodegas_badge_fmt: str


class KardexConsolidadoService:
    """
    Servicio para generar el informe PDF del Kardex Consolidado.

    Muestra los movimientos de MÚLTIPLES productos organizados por bodega,
    incluyendo saldos, costos, promedios y estadísticas de variación.
    """

    # =========================================================================
    # CÁLCULO COMÚN: Datos compartidos entre PDF y Excel
    # =========================================================================

    @classmethod
    def calcular_datos(
        cls,
        request,
        params: KardexConsolidadoParamsDTO,
    ) -> KardexConsolidadoDatosDTO:
        """
        Calcula todos los datos del Kardex Consolidado.

        Centraliza la validación de fechas, obtención de bodegas, productos,
        movimientos, totales y filtros. Usado tanto por el exportador PDF
        como el Excel.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con parámetros de filtrado.

        Returns:
            KardexConsolidadoDatosDTO con todos los datos calculados.

        Raises:
            ValueError: Si las fechas son inválidas o no hay datos.
        """
        # --- Validar fechas ---
        fecha_desde_obj, fecha_hasta_obj = validar_rango_fechas(
            params.fecha_desde, params.fecha_hasta
        )

        # --- Obtener bodegas ---
        bodegas = Bodega.objects.filter(
            id__in=params.bodegas_ids, maneja_existencias=True
        ).order_by("prefijo")
        if not bodegas.exists():
            raise ValueError(
                "No se encontraron bodegas con los IDs proporcionados que manejen existencias"
            )

        # --- Obtener productos filtrados ---
        productos = cls._obtener_productos_filtrados(
            params.producto_id,
            params.grupos_ids,
            params.subgrupos_ids,
            params.tipos_inventarios_ids,
            params.unidades_medida_ids,
            params.referencia,
            params.incluir_sin_existencias,
        )

        # --- Construir datos por bodega ---
        bodegas_data = cls._construir_datos_por_bodega(
            bodegas,
            productos,
            fecha_desde_obj,
            fecha_hasta_obj,
            params.tipos_documento_ids,
            params.incluir_sin_existencias,
        )

        # --- Calcular totales generales ---
        totales = cls._calcular_totales_generales(bodegas_data)

        # --- Construir filtros para mostrar en el reporte ---
        filtros_display = cls._construir_filtros_display_consolidado(
            fecha_desde_obj,
            fecha_hasta_obj,
            params.bodegas_ids,
            params.producto_id,
            productos,
            params.grupos_ids,
            params.subgrupos_ids,
            params.tipos_inventarios_ids,
            params.tipos_documento_ids,
            params.unidades_medida_ids,
            params.referencia,
        )

        # --- Obtener datos de empresa ---
        empresa = cls._obtener_datos_empresa(request)

        num_bodegas = len(bodegas_data)
        bodegas_badge_fmt = (
            f"{num_bodegas} bodega" if num_bodegas == 1 else f"{num_bodegas} bodegas"
        )

        return KardexConsolidadoDatosDTO(
            bodegas_data=bodegas_data,
            totales=totales,
            filtros_display=filtros_display,
            empresa=empresa,
            fecha_desde=fecha_desde_obj,
            fecha_hasta=fecha_hasta_obj,
            num_bodegas=num_bodegas,
            bodegas_badge_fmt=bodegas_badge_fmt,
        )

    # =========================================================================
    # MÉTODO PRINCIPAL: Exportación a PDF
    # =========================================================================

    @classmethod
    def export_kardex_consolidado_pdf(
        cls,
        request,
        params: KardexConsolidadoParamsDTO,
    ) -> FileResponse:
        """
        Exporta el Kardex Consolidado a PDF.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado y configuración.

        Returns:
            FileResponse con el PDF generado.

        Raises:
            ValueError: Si las fechas son inválidas o no hay datos.
        """
        # --- Calcular todos los datos (uso compartido con Excel) ---
        d = cls.calcular_datos(request, params)

        # --- Datos exclusivos del PDF ---
        logo_ctx = DocumentoImpresionService.get_logo_context(request)

        distribucion_bodegas = cls._calcular_distribucion_bodegas(
            d.bodegas_data, d.totales["cantidad"]
        )

        # --- Construir contexto para el template ---
        context = {
            "empresa": d.empresa,
            **logo_ctx,
            "fecha_generacion": datetime.now(),
            "filtros": d.filtros_display,
            "bodegas": d.bodegas_data,
            "total_general_cantidad": formato_colombiano(d.totales["cantidad"]),
            "total_general_cantidad_longitud": len(
                formato_colombiano(d.totales["cantidad"])
            ),
            "total_general_costo": formato_colombiano(d.totales["costo"]),
            "total_general_costo_longitud": len(formato_colombiano(d.totales["costo"])),
            "total_general_cant_entradas": formato_colombiano(
                d.totales["cant_entradas"]
            ),
            "total_general_valor_entradas": formato_colombiano(
                d.totales["valor_entradas"]
            ),
            "total_general_cant_salidas": formato_colombiano(d.totales["cant_salidas"]),
            "total_general_valor_salidas": formato_colombiano(
                d.totales["valor_salidas"]
            ),
            "porcentaje_entradas_general": d.totales["pct_entradas"],
            "porcentaje_salidas_general": d.totales["pct_salidas"],
            "total_transacciones_general": d.totales["transacciones"],
            "total_bodegas": d.num_bodegas,
            "bodegas_badge_fmt": d.bodegas_badge_fmt,
            "distribucion_bodegas": distribucion_bodegas,
        }

        # --- Generar PDF ---
        html = render_to_string("pdf_templates/kardex_consolidado.html", context)
        pdf_bytes = HTML(string=html).write_pdf()

        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="kardex_consolidado_{d.fecha_desde:%Y%m%d}_{d.fecha_hasta:%Y%m%d}.pdf"'
        )
        return response

    # =========================================================================
    # MÉTODOS AUXILIARES: Obtención de datos comunes
    # =========================================================================

    @classmethod
    def _obtener_logo(cls, request) -> str:
        """Obtiene el logo de la empresa en formato base64."""
        return DocumentoImpresionService.get_logo(request)

    @classmethod
    def _obtener_datos_empresa(cls, request) -> Dict:
        """Obtiene los datos de la empresa desde la sesión."""
        return DocumentoImpresionService.get_datos_empresa(request)

    @classmethod
    def _obtener_productos_filtrados(
        cls,
        producto_id: Optional[int],
        grupos_ids: Optional[List[int]],
        subgrupos_ids: Optional[List[int]],
        tipos_inventarios_ids: Optional[List[int]],
        unidades_medida_ids: Optional[List[int]],
        referencia: Optional[str],
        incluir_sin_existencias: bool,
    ):
        """
        Obtiene los productos que cumplen con los filtros especificados.

        Si se indica un producto_id específico, se filtra solo por ese dato
        sin aplicar filtros de activo ni maneja_existencias. Se emite un warning
        si el producto está inactivo para reportes históricos.

        Returns:
            QuerySet de productos filtrados (optimizado con .only()).

        Raises:
            ValueError: Si no se encuentran productos.
        """
        # Si hay producto específico, solo filtrar por ese ID sin validar activo/existencias
        if producto_id:
            filtros = Q(id=producto_id)
        else:
            # Aplicar filtros de activo y maneja_existencias solo cuando no hay producto específico
            filtros = Q(activo=True)
            if not incluir_sin_existencias:
                filtros &= Q(maneja_existencias=True)

            if grupos_ids:
                filtros &= Q(grupo_id__in=grupos_ids)
            if subgrupos_ids:
                filtros &= Q(subgrupo_id__in=subgrupos_ids)
            if tipos_inventarios_ids:
                filtros &= Q(tipo_inventario_id__in=tipos_inventarios_ids)
            if unidades_medida_ids:
                filtros &= Q(unidad_medida_id__in=unidades_medida_ids)
            if referencia:
                filtros &= Q(referencia__icontains=referencia)

        # Optimización: solo cargar campos necesarios
        productos = (
            Producto.objects.filter(filtros)
            .select_related("grupo", "subgrupo", "tipo_inventario", "unidad_medida")
            .only(
                "id",
                "codigo",
                "descripcion",
                "activo",
                "referencia",
                "grupo__id",
                "grupo__descripcion",
                "subgrupo__id",
                "subgrupo__descripcion",
                "tipo_inventario__id",
                "tipo_inventario__descripcion",
                "unidad_medida__id",
                "unidad_medida__codigo",
                "unidad_medida__descripcion",
            )
            .order_by("codigo")
        )

        if not productos.exists():
            if producto_id:
                raise ValueError(f"No se encontró el producto con ID {producto_id}")
            logger.warning(
                "Kardex consolidado sin productos para filtros: grupos=%s, subgrupos=%s, "
                "tipos=%s, unidades=%s, referencia=%s",
                grupos_ids,
                subgrupos_ids,
                tipos_inventarios_ids,
                unidades_medida_ids,
                referencia,
            )
            return Producto.objects.none()

        # Mejora 2: Advertir si el producto específico está inactivo (reportes históricos)
        if producto_id:
            producto = productos.first()
            if producto and not producto.activo:
                logger.warning(
                    f"Generando Kardex Consolidado para producto inactivo: "
                    f"ID={producto_id}, Código={producto.codigo}, Descripción={producto.descripcion}"
                )

        return productos

    # =========================================================================
    # MÉTODOS DE CONSTRUCCIÓN DE DATOS
    # =========================================================================

    @classmethod
    def _construir_datos_por_bodega(
        cls,
        bodegas,
        productos,
        fecha_desde: date,
        fecha_hasta: date,
        tipos_documento_ids: Optional[List[int]],
        incluir_sin_existencias: bool,
    ) -> List[Dict]:
        """
        Construye la estructura de datos agrupada por bodega para el reporte.

        Returns:
            Lista de dicts con datos de cada bodega y sus productos.
        """
        bodegas_data = []

        for bodega in bodegas:
            productos_bodega = []
            totales_bodega = {"cant_e": 0, "valor_e": 0, "cant_s": 0, "valor_s": 0}

            for producto in productos:
                mov_data = cls._kardex_consolidado_movimientos(
                    producto.id,
                    bodega.id,
                    fecha_desde,
                    fecha_hasta,
                    tipos_documento_ids,
                )

                # Omitir productos sin movimientos ni saldo si no se incluyen
                if (
                    not mov_data["movimientos"]
                    and mov_data["saldo_inicial"] == 0
                    and not incluir_sin_existencias
                ):
                    continue

                productos_bodega.append(
                    cls._formatear_producto_bodega(producto, mov_data)
                )

                # Acumular totales de bodega
                totales_bodega["cant_e"] += mov_data["total_cant_entradas"]
                totales_bodega["valor_e"] += mov_data["total_valor_entradas"]
                totales_bodega["cant_s"] += mov_data["total_cant_salidas"]
                totales_bodega["valor_s"] += mov_data["total_valor_salidas"]

            # Solo agregar bodega si tiene productos
            if productos_bodega:
                bodegas_data.append(
                    {
                        "codigo": bodega.prefijo,
                        "nombre": bodega.descripcion,
                        "productos": productos_bodega,
                        "total_cant_entradas": formato_colombiano(
                            totales_bodega["cant_e"]
                        ),
                        "total_valor_entradas": formato_colombiano(
                            totales_bodega["valor_e"]
                        ),
                        "total_cant_salidas": formato_colombiano(
                            totales_bodega["cant_s"]
                        ),
                        "total_valor_salidas": formato_colombiano(
                            totales_bodega["valor_s"]
                        ),
                    }
                )

        return bodegas_data

    @classmethod
    def _formatear_producto_bodega(cls, producto, mov_data: Dict) -> Dict:
        """
        Formatea los datos de un producto para incluir en el reporte.

        Args:
            producto: Instancia de Producto.
            mov_data: Diccionario con movimientos y totales.

        Returns:
            Diccionario con datos formateados del producto.
        """
        return {
            "codigo": producto.codigo,
            "descripcion": producto.descripcion,
            "descripcion_completa": f"{producto.codigo.strip()} => {producto.descripcion}",
            "unidad_medida": (
                producto.unidad_medida.codigo if producto.unidad_medida else ""
            ),
            "saldo_inicial": formato_colombiano(mov_data["saldo_inicial"]),
            "movimientos": mov_data["movimientos"],
            "subtotal_cant_entradas": formato_colombiano(
                mov_data["total_cant_entradas"]
            ),
            "subtotal_valor_entradas": formato_colombiano(
                mov_data["total_valor_entradas"]
            ),
            "subtotal_cant_salidas": formato_colombiano(mov_data["total_cant_salidas"]),
            "subtotal_valor_salidas": formato_colombiano(
                mov_data["total_valor_salidas"]
            ),
            "saldo_final": formato_colombiano(mov_data["saldo_final"]),
            "valor_total_final": formato_colombiano(mov_data["valor_total_final"]),
            "costo_promedio_final": formato_colombiano(
                mov_data["costo_promedio_final"]
            ),
            # Valores raw para cálculos posteriores
            "_saldo_final_raw": mov_data["saldo_final"],
            "_valor_total_final_raw": mov_data["valor_total_final"],
            "_subtotal_cant_entradas_raw": mov_data["total_cant_entradas"],
            "_subtotal_valor_entradas_raw": mov_data["total_valor_entradas"],
            "_subtotal_cant_salidas_raw": mov_data["total_cant_salidas"],
            "_subtotal_valor_salidas_raw": mov_data["total_valor_salidas"],
        }

    @classmethod
    def _calcular_totales_generales(cls, bodegas_data: List[Dict]) -> Dict:
        """
        Calcula los totales generales a partir de los datos de bodegas.

        Returns:
            Diccionario con totales, porcentajes y conteos.
        """

        def sum_raw(key):
            return sum(sum(p.get(key, 0) for p in b["productos"]) for b in bodegas_data)

        cant_e = sum_raw("_subtotal_cant_entradas_raw")
        cant_s = sum_raw("_subtotal_cant_salidas_raw")
        total_mov = cant_e + cant_s
        cantidad = sum_raw("_saldo_final_raw")
        costo = sum_raw("_valor_total_final_raw")
        transacciones = sum(
            sum(len(p.get("movimientos", [])) for p in b["productos"])
            for b in bodegas_data
        )

        return {
            "cantidad": cantidad,
            "costo": costo,
            "cant_entradas": cant_e,
            "valor_entradas": sum_raw("_subtotal_valor_entradas_raw"),
            "cant_salidas": cant_s,
            "valor_salidas": sum_raw("_subtotal_valor_salidas_raw"),
            "pct_entradas": round(cant_e / total_mov * 100, 1) if total_mov > 0 else 0,
            "pct_salidas": round(cant_s / total_mov * 100, 1) if total_mov > 0 else 0,
            "transacciones": transacciones,
        }

    @classmethod
    def _calcular_distribucion_bodegas(
        cls,
        bodegas_data: List[Dict],
        total_general_cantidad: float = 0,
    ) -> List[Dict]:
        """
        Calcula la distribución de saldos y costos por bodega para gráficos.

        Returns:
            Lista de dicts con nombre, código, cantidad y costo por bodega.
        """
        return [
            {
                "nombre": b["nombre"],
                "codigo": b["codigo"],
                "cantidad": sum(p.get("_saldo_final_raw", 0) for p in b["productos"]),
                "costo": sum(
                    p.get("_valor_total_final_raw", 0) for p in b["productos"]
                ),
            }
            for b in bodegas_data
        ]

    # =========================================================================
    # MÉTODOS DE FILTROS: Construcción de contexto para templates
    # =========================================================================

    @classmethod
    def _construir_filtros_display_consolidado(
        cls,
        fecha_desde,
        fecha_hasta,
        bodegas_ids,
        producto_id,
        productos,
        grupos_ids,
        subgrupos_ids,
        tipos_inventarios_ids,
        tipos_documento_ids,
        unidades_medida_ids,
        referencia,
    ) -> Dict:
        """
        Construye los filtros para mostrar en el reporte PDF.

        Returns:
            Diccionario con fechas y nombres de filtros aplicados.
        """

        def get_filtro_display(ids, model, label_genero="masculino"):
            """
            Retorna 'Todos/Todas' si se seleccionaron todos, o lista separada por comas.

            Args:
                ids: Lista de IDs seleccionados.
                model: Modelo Django a consultar.
                label_genero: 'masculino' para 'Todos', 'femenino' para 'Todas'.

            Returns:
                String con el texto del filtro o None si no aplica.
            """
            if not ids:
                return None

            # Determinar label según género
            label_todos = "Todas" if label_genero == "femenino" else "Todos"

            # Para Bodega, filtrar solo las que manejan existencias y están activas
            if model == Bodega:
                todos_ids = set(
                    model.objects.filter(
                        activo=True, maneja_existencias=True
                    ).values_list("id", flat=True)
                )
            else:
                todos_ids = set(
                    model.objects.filter(activo=True).values_list("id", flat=True)
                )

            if set(ids) >= todos_ids or len(ids) >= len(todos_ids):
                return label_todos

            nombres = list(
                model.objects.filter(id__in=ids).values_list("descripcion", flat=True)
            )
            return ", ".join(nombres) if nombres else None

        # Datos del producto específico (si aplica)
        producto_info = cls._obtener_info_producto_especifico(producto_id, productos)

        return {
            "fecha_desde": fecha_desde.strftime("%d/%m/%Y"),
            "fecha_hasta": fecha_hasta.strftime("%d/%m/%Y"),
            "fecha_desde_ymd": fecha_desde.strftime("%Y/%m/%d"),
            "fecha_hasta_ymd": fecha_hasta.strftime("%Y/%m/%d"),
            "bodegas": get_filtro_display(bodegas_ids, Bodega, "femenino"),
            "producto_nombre": producto_info.nombre,
            "producto_grupo": producto_info.grupo,
            "producto_subgrupo": producto_info.subgrupo,
            "producto_tipo_inventario": producto_info.tipo_inventario,
            "producto_unidad_medida": producto_info.unidad_medida,
            "producto_referencia": producto_info.referencia,
            "grupos": (
                None
                if producto_id
                else get_filtro_display(grupos_ids, Grupo, "masculino")
            ),
            "subgrupos": (
                None
                if producto_id
                else get_filtro_display(subgrupos_ids, Subgrupo, "masculino")
            ),
            "tipos_inventario": (
                None
                if producto_id
                else get_filtro_display(
                    tipos_inventarios_ids, TipoDeInventario, "masculino"
                )
            ),
            "tipos_documento": get_filtro_display(
                tipos_documento_ids, TipoDocumento, "masculino"
            ),
            "unidades_medida": (
                None
                if producto_id
                else get_filtro_display(unidades_medida_ids, UnidadDeMedida, "femenino")
            ),
            "referencia": (
                None
                if producto_id
                else (referencia.strip() if referencia and referencia.strip() else None)
            ),
        }

    @classmethod
    def _obtener_info_producto_especifico(
        cls, producto_id: Optional[int], productos
    ) -> ProductoInfoDTO:
        """
        Obtiene información del producto específico para mostrar en filtros.

        Returns:
            Instancia de ProductoInfoDTO con datos del producto o vacía si no aplica.
        """
        if not producto_id or not productos.exists():
            return ProductoInfoDTO()

        p = productos.first()
        return ProductoInfoDTO(
            nombre=f"{p.codigo} - {p.descripcion}",
            grupo=p.grupo.descripcion if p.grupo else None,
            subgrupo=p.subgrupo.descripcion if p.subgrupo else None,
            tipo_inventario=(
                p.tipo_inventario.descripcion if p.tipo_inventario else None
            ),
            unidad_medida=p.unidad_medida.descripcion if p.unidad_medida else None,
            referencia=p.referencia if p.referencia else None,
        )

    # =========================================================================
    # MÉTODOS DE CÁLCULO: Movimientos y saldos
    # =========================================================================

    @classmethod
    def _kardex_consolidado_movimientos(
        cls,
        producto_id: int,
        bodega_id: int,
        fecha_desde: date,
        fecha_hasta: date,
        tipos_documento_ids: Optional[List[int]] = None,
    ) -> Dict:
        """
        Obtiene los movimientos de un producto en una bodega para el Kardex Consolidado.

        Calcula saldo inicial, procesa movimientos y retorna totales con costos promedio.

        Proceso:
        1. Obtiene saldo y valor del mes anterior
        2. Filtra movimientos del periodo (entradas y salidas)
        3. Aplica método de costo promedio ponderado
        4. Calcula totales y saldo final

        Args:
            producto_id: ID del producto.
            bodega_id: ID de la bodega.
            fecha_desde: Fecha inicial del periodo.
            fecha_hasta: Fecha final del periodo.
            tipos_documento_ids: Lista de IDs de tipos de documento (opcional).

        Returns:
            Diccionario con saldo inicial, movimientos, totales y saldo final.
        """
        # --- Calcular saldo inicial del mes anterior ---
        saldo_inicial, valor_inv_inicial = cls._obtener_saldo_mes_anterior(
            producto_id, bodega_id, fecha_desde
        )

        # --- Consultar movimientos ---
        filtros = Q(
            producto_id=producto_id,
            documento__fecha__gte=fecha_desde,
            documento__fecha__lte=fecha_hasta,
        ) & (Q(bodega_id=bodega_id) | Q(bodega_destino_id=bodega_id))

        if tipos_documento_ids:
            filtros &= Q(documento__tipo_de_documento_id__in=tipos_documento_ids)

        items = (
            DocumentoItem.objects.filter(filtros)
            .select_related(
                "documento", "documento__tipo_de_documento", "bodega", "bodega_destino"
            )
            .order_by("documento__fecha", "documento__created_at", "id")
        )

        # --- Procesar movimientos ---
        movimientos, totales, saldo, valor_inv = cls._procesar_movimientos_consolidado(
            items, bodega_id, saldo_inicial, valor_inv_inicial
        )

        # --- Calcular promedio y valor final ---
        # Fórmula: Costo Promedio Final = |Valor Total Inventario| / Saldo Final
        promedio_final = abs(valor_inv / saldo) if saldo != 0 else Decimal("0")

        return {
            "saldo_inicial": saldo_inicial,
            "movimientos": movimientos,
            "total_cant_entradas": float(totales.cant_e),
            "total_valor_entradas": float(totales.valor_e),
            "total_cant_salidas": float(totales.cant_s),
            "total_valor_salidas": float(totales.valor_s),
            "saldo_final": float(saldo),
            "costo_promedio_final": float(promedio_final),
            "valor_total_final": float(saldo * promedio_final),
        }

    @classmethod
    def _obtener_saldo_mes_anterior(
        cls, producto_id: int, bodega_id: int, fecha_desde: date
    ) -> tuple:
        """
        Obtiene el saldo y valor de inventario del mes anterior.

        Returns:
            Tupla (saldo_inicial, valor_inventario_inicial).
        """
        mes_ant = fecha_desde.month - 1
        anio_ant = fecha_desde.year if mes_ant >= 1 else fecha_desde.year - 1
        mes_ant = mes_ant if mes_ant >= 1 else 12

        saldo_qs = SaldoProducto.objects.filter(
            producto_id=producto_id, bodega_id=bodega_id, anio=anio_ant, mes=mes_ant
        ).first()

        saldo_inicial = float(saldo_qs.saldo_total) if saldo_qs else 0.0
        valor_inv_inicial = float(saldo_qs.costo_total) if saldo_qs else 0.0

        return saldo_inicial, valor_inv_inicial

    @classmethod
    def _procesar_movimientos_consolidado(
        cls,
        items,
        bodega_id: int,
        saldo_inicial: float,
        valor_inv_inicial: float,
    ) -> tuple:
        """
        Procesa los items de documento y genera la lista de movimientos.

        Aplica el método de costo promedio ponderado para calcular el valor del inventario:
        - Fórmula: Costo Promedio = Valor Total Inventario / Cantidad Total en Stock
        - Para entradas: suma cantidad y valor al inventario
        - Para salidas: resta cantidad y valor del inventario
        - El promedio se recalcula después de cada movimiento

        Returns:
            Tupla (movimientos, totales, saldo_final, valor_inventario_final).
        """
        movimientos = []
        saldo = Decimal(str(saldo_inicial))
        valor_inv = Decimal(str(valor_inv_inicial))
        totales = TotalesMovimientoDTO()

        for item in items:
            doc = item.documento
            tipo_doc = doc.tipo_de_documento
            cantidad = Decimal(str(item.cantidad or 0))

            # CORRECCIÓN H-002: Usar precio_unitario/precio_total como fallback
            # cuando costo_unitario/costo_total son 0 (común en documentos de salida)
            costo_unit = Decimal(str(item.costo_unitario or 0))
            costo_tot = Decimal(str(item.costo_total or 0))

            # Si costo_unitario es 0, usar precio_unitario como fallback
            if costo_unit == 0:
                costo_unit = Decimal(str(item.precio_unitario or 0))
            # Si costo_total es 0, usar precio_total o calcular desde unitario × cantidad
            if costo_tot == 0:
                costo_tot = Decimal(str(item.precio_total or 0))
                if costo_tot == 0 and costo_unit > 0:
                    costo_tot = costo_unit * cantidad

            traslado_unit = Decimal(str(item.traslado_costo_unitario or 0))
            traslado_tot = Decimal(str(item.traslado_costo_total or 0))

            # Usar métodos del modelo TipoDocumento
            es_traslado = (
                tipo_doc.es_traslado()
                if tipo_doc
                else (item.bodega_id and item.bodega_destino_id)
            )
            numero_doc = str(doc.numero_documento or doc.id)

            def crear_movimiento(
                es_entrada: bool, cant: Decimal, unit: Decimal, total: Decimal
            ) -> Dict:
                """
                Crea un registro de movimiento y actualiza saldos usando costo promedio ponderado.

                Fórmulas aplicadas:
                - Si es entrada:
                    * Nuevo Saldo = Saldo Anterior + Cantidad Entrada
                    * Nuevo Valor Inventario = Valor Anterior + Costo Total Entrada
                - Si es salida:
                    * Nuevo Saldo = Saldo Anterior - Cantidad Salida
                    * Nuevo Valor Inventario = Valor Anterior - Costo Total Salida
                - Costo Promedio Ponderado = |Valor Inventario| / Saldo (si Saldo > 0, sino usar costo unitario)
                - Valor Total = Saldo × Costo Promedio Ponderado

                Returns:
                    Diccionario con datos formateados del movimiento.
                """
                nonlocal saldo, valor_inv
                if es_entrada:
                    saldo += cant
                    valor_inv += total
                    totales.cant_e += cant
                    totales.valor_e += total
                else:
                    saldo -= cant
                    valor_inv -= total
                    totales.cant_s += cant
                    totales.valor_s += total

                # Calcular costo promedio ponderado
                # Fórmula: Promedio = |Valor Total Inventario| / Cantidad en Stock
                promedio = abs(valor_inv / saldo) if saldo != 0 else unit
                valor_total_calc = saldo * promedio

                # Usar dataclass MovimientoKardexDTO para type safety
                movimiento = MovimientoKardexDTO(
                    fecha=doc.fecha,
                    tipo_documento=tipo_doc.codigo if tipo_doc else "",
                    tipo_documento_desc=tipo_doc.descripcion if tipo_doc else "",
                    numero=numero_doc,
                    dcto=doc.documento_externo or "",
                    cant_entrada=(
                        formato_colombiano(float(cant)) if es_entrada else None
                    ),
                    valor_unitario_entrada=(
                        formato_colombiano(float(unit)) if es_entrada else None
                    ),
                    total_entrada=(
                        formato_colombiano(float(total)) if es_entrada else None
                    ),
                    cant_salida=(
                        formato_colombiano(float(cant)) if not es_entrada else None
                    ),
                    valor_unitario_salida=(
                        formato_colombiano(float(unit)) if not es_entrada else None
                    ),
                    total_salida=(
                        formato_colombiano(float(total)) if not es_entrada else None
                    ),
                    saldo=formato_colombiano(float(saldo)),
                    promedio=formato_colombiano(float(promedio)),
                    valor_total=formato_colombiano(float(valor_total_calc)),
                )
                return movimiento.to_dict()

            # Procesar según tipo de movimiento
            if es_traslado:
                if item.bodega_id == bodega_id:  # Salida desde esta bodega
                    movimientos.append(
                        crear_movimiento(False, cantidad, costo_unit, costo_tot)
                    )
                if item.bodega_destino_id == bodega_id:  # Entrada a esta bodega
                    movimientos.append(
                        crear_movimiento(True, cantidad, traslado_unit, traslado_tot)
                    )
            else:
                # Usar método del modelo para determinar si es entrada
                es_entrada = tipo_doc.es_entrada() if tipo_doc else False
                movimientos.append(
                    crear_movimiento(es_entrada, cantidad, costo_unit, costo_tot)
                )

        return movimientos, totales, saldo, valor_inv
