"""
Saldos Detallado Service
========================
Genera el informe PDF de Saldos Detallados de inventario.

Este servicio proporciona:
- Exportación de saldos por producto/bodega a una fecha de corte.
- Soporte para métodos de valorización: costo promedio y costo último.
- Cálculo de saldos a cualquier fecha (no solo fin de mes).
- Gráficos de distribución por bodega.

Fórmulas de Valorización:
-------------------------
1. **Costo Promedio**:
   - Costo Total = ``ine_saldo_producto.costo_total``
     (o valor acumulado con movimientos)
   - Costo Unitario (promedio) = Costo Total / Cantidad (saldo)
   - Si cantidad = 0 → costo unitario = 0 (evita división por cero)
   - Si ``Producto.costo_ultimo`` = 0 → costo unitario y total = 0 (empresa sin costos)

2. **Costo Último**:
   - Costo Unitario = Producto.costo_ultimo
   - Costo Total = Saldo × Costo Unitario

3. **Aplicación de Movimientos**:
   - Entrada: Saldo += Cantidad; Valor += Costo
   - Salida: Saldo -= Cantidad; Valor -= Costo
   - Traslado Salida: Saldo -= Cantidad; Valor -= Costo
   - Traslado Entrada: Saldo += Cantidad; Valor += Traslado_Costo
"""

from django.utils.translation import gettext as _

# pylint: disable=too-many-instance-attributes,too-many-locals,too-many-arguments
# pylint: disable=logging-fstring-interpolation,raise-missing-from,no-else-return

import logging
import math
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from django.db.models import Q, Sum
from django.http import HttpResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.core.constants.informe_chart_colors import INFORME_DONA_PALETTE
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import DocumentoItem, SaldoProducto
from ewoa.inventory.models.productos import Grupo, Producto, Subgrupo, TipoDeInventario
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)


# =========================================================================
# ESTRUCTURAS DE DATOS: Dataclasses para tipado fuerte
# =========================================================================


@dataclass
class SaldosDetalladoParamsDTO:
    """Parámetros de entrada para generar el informe de Saldos Detallados (Data Transfer
    Object).

    Attributes:
        fecha_corte: Fecha de corte en formato 'YYYY-MM-DD'.
        bodegas_ids: Lista de IDs de bodegas a incluir.
        metodo_valorizacion: 'costo_promedio' o 'costo_ultimo'.
        producto_id: ID de producto específico (opcional).
        grupos_ids: Lista de IDs de grupos (opcional).
        subgrupos_ids: Lista de IDs de subgrupos (opcional).
        tipos_inventarios_ids: Lista de IDs de tipos de inventario (opcional).
        unidades_medida_ids: Lista de IDs de unidades de medida (opcional).
        incluir_sin_existencias: Si True, incluye productos con saldo 0.
        option_key: Clave de opción adicional (reservado).
    """

    fecha_corte: str
    bodegas_ids: List[int]
    metodo_valorizacion: str
    producto_id: Optional[int] = None
    grupos_ids: Optional[List[int]] = None
    subgrupos_ids: Optional[List[int]] = None
    tipos_inventarios_ids: Optional[List[int]] = None
    unidades_medida_ids: Optional[List[int]] = None
    incluir_sin_existencias: bool = False
    incluir_costos: bool = True
    incluir_separado: bool = False
    option_key: str = ""


@dataclass
class SaldosDetalladoDatosDTO:
    """Datos calculados del informe de Saldos Detallados, compartidos entre exportadores
    (PDF, Excel).

    Centraliza toda la lógica de cálculo para evitar duplicación entre formatos de
    exportación (DRY). Cada exportador solo se encarga de la presentación.
    """

    bodegas_data: List[Dict]
    total_cantidad: float
    total_costo: float
    filtros_display: Dict
    empresa: Dict
    fecha_corte: date
    distribucion_bodegas: List[Dict]
    total_productos: int
    num_bodegas: int
    bodegas_badge_fmt: str
    incluir_costos: bool = True
    incluir_separado: bool = False
    total_comprometido_separado: float = 0.0
    total_disponible: float = 0.0


class SaldosDetalladoService:
    """Servicio para generar el informe PDF de Saldos Detallados.

    Muestra los saldos por producto y bodega a una fecha de corte específica, con
    valorización según método seleccionado (costo promedio o último).
    """

    # =========================================================================
    # CONSTANTES: Paleta de colores para gráficos
    # =========================================================================

    PALETA_COLORES = INFORME_DONA_PALETTE

    # Diccionario de métodos de valorización para display
    METODOS_VALORIZACION = {
        "costo_promedio": "Costo Promedio",
        "costo_ultimo": "Costo Último",
    }

    # =========================================================================
    # CÁLCULO COMÚN: Datos compartidos entre PDF y Excel
    # =========================================================================

    @classmethod
    def _metricas_resumen_informe_saldos_detallado(
        cls, bodegas_data: List[Dict]
    ) -> Tuple[int, int, str]:
        total_productos = sum(
            len(b["productos"]) for b in bodegas_data if not b.get("sin_movimiento")
        )
        num_bodegas = len(bodegas_data)
        bodegas_con_saldo = len(
            [b for b in bodegas_data if not b.get("sin_movimiento")]
        )
        bodegas_badge_fmt = (
            f"{bodegas_con_saldo} bodega"
            if bodegas_con_saldo == 1
            else f"{bodegas_con_saldo} bodegas"
        )
        return total_productos, num_bodegas, bodegas_badge_fmt

    @classmethod
    def calcular_datos(
        cls,
        request,
        params: SaldosDetalladoParamsDTO,
    ) -> SaldosDetalladoDatosDTO:
        """Calcula todos los datos del informe de Saldos Detallados.

        Centraliza la validación de fecha, obtención de bodegas, productos,
        saldos, totales y filtros. Usado tanto por el exportador PDF como el Excel.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con parámetros de filtrado.

        Returns:
            SaldosDetalladoDatosDTO con todos los datos calculados.

        Raises:
            ValueError: Si la fecha o filtros son inválidos.
        """
        # --- Validar fecha de corte ---
        fecha_corte_obj = cls._validar_fecha_corte(params.fecha_corte)
        es_ultimo_dia = (
            fecha_corte_obj.day
            == monthrange(fecha_corte_obj.year, fecha_corte_obj.month)[1]
        )

        # --- Obtener bodegas válidas ---
        bodegas_qs = cls._obtener_bodegas_validas(params.bodegas_ids)

        # --- Obtener productos filtrados ---
        productos_qs = cls._obtener_productos_filtrados(
            params.producto_id,
            params.grupos_ids,
            params.subgrupos_ids,
            params.tipos_inventarios_ids,
            params.unidades_medida_ids,
        )

        comprometido_map: Dict[tuple, Decimal] = {}
        if params.incluir_separado:
            bodega_ids_list = list(bodegas_qs.values_list("id", flat=True))
            producto_ids_list = list(productos_qs.values_list("id", flat=True))
            comprometido_map = cls._mapa_comprometido_separados(
                bodega_ids_list, producto_ids_list
            )

        # --- Construir datos por bodega ---
        bodegas_data, total_cantidad, total_costo = cls._construir_datos_por_bodega(
            bodegas_qs,
            productos_qs,
            fecha_corte_obj,
            es_ultimo_dia,
            params.metodo_valorizacion,
            params.incluir_sin_existencias,
            params.incluir_costos,
            params.incluir_separado,
            comprometido_map,
        )

        # --- Distribución para gráfico (solo bodegas con movimiento) ---
        distribucion_bodegas = cls._preparar_distribucion_bodegas(
            [b for b in bodegas_data if not b.get("sin_movimiento")]
        )

        # --- Obtener datos de empresa ---
        empresa = cls._obtener_datos_empresa(request)

        # --- Construir filtros para mostrar ---
        filtros_display = cls._construir_filtros_display_saldos(
            fecha_corte_obj,
            params.bodegas_ids,
            params.producto_id,
            productos_qs,
            params.grupos_ids,
            params.subgrupos_ids,
            params.tipos_inventarios_ids,
            params.unidades_medida_ids,
            params.metodo_valorizacion,
            params.incluir_costos,
            params.incluir_sin_existencias,
            params.incluir_separado,
        )

        total_productos, num_bodegas, bodegas_badge_fmt = (
            cls._metricas_resumen_informe_saldos_detallado(bodegas_data)
        )

        total_comprometido = Decimal("0")
        total_disponible = Decimal("0")
        if params.incluir_separado:
            for bod in bodegas_data:
                if bod.get("sin_movimiento"):
                    continue
                total_comprometido += Decimal(
                    str(bod.get("total_comprometido_separado", 0))
                )
                total_disponible += Decimal(str(bod.get("total_disponible", 0)))

        return SaldosDetalladoDatosDTO(
            bodegas_data=bodegas_data,
            total_cantidad=float(total_cantidad),
            total_costo=float(total_costo),
            filtros_display=filtros_display,
            empresa=empresa,
            fecha_corte=fecha_corte_obj,
            distribucion_bodegas=distribucion_bodegas,
            total_productos=total_productos,
            num_bodegas=num_bodegas,
            bodegas_badge_fmt=bodegas_badge_fmt,
            incluir_costos=params.incluir_costos,
            incluir_separado=params.incluir_separado,
            total_comprometido_separado=float(total_comprometido),
            total_disponible=float(total_disponible),
        )

    # =========================================================================
    # MÉTODO PRINCIPAL: Exportación a PDF
    # =========================================================================

    @classmethod
    def export_saldos_detallado_pdf(
        cls,
        request,
        params: SaldosDetalladoParamsDTO,
    ) -> HttpResponse:
        """Genera el PDF del informe de Saldos Detallados.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado y configuración.

        Returns:
            HttpResponse con el PDF generado.

        Raises:
            ValueError: Si la fecha o filtros son inválidos.
        """
        # --- Calcular todos los datos (uso compartido con Excel) ---
        d = cls.calcular_datos(request, params)

        # --- Datos exclusivos del PDF ---
        logo_ctx = DocumentoImpresionService.get_logo_context(request)

        distribucion_bodegas_pdf = list(d.distribucion_bodegas)
        cls._agregar_datos_grafico(
            distribucion_bodegas_pdf, d.total_cantidad, "cantidad"
        )

        # --- Construir contexto para el template ---
        context = {
            "empresa": d.empresa,
            **logo_ctx,
            "fecha_generacion": datetime.now(),
            "filtros": d.filtros_display,
            "bodegas": d.bodegas_data,
            "total_general_cantidad": formato_colombiano(d.total_cantidad),
            "total_general_costo": formato_colombiano(d.total_costo),
            "total_general_comprometido": formato_colombiano(
                d.total_comprometido_separado
            ),
            "total_general_disponible": formato_colombiano(d.total_disponible),
            "total_general_costo_longitud": len(formato_colombiano(d.total_costo)),
            "total_productos": d.total_productos,
            "total_bodegas": d.num_bodegas,
            "bodegas_badge_fmt": d.bodegas_badge_fmt,
            "distribucion_bodegas": distribucion_bodegas_pdf,
            "incluir_costos": d.incluir_costos,
            "incluir_separado": d.incluir_separado,
        }

        # --- Generar PDF ---
        html = render_to_string("pdf_templates/saldos_detallado.html", context)
        response = HttpResponse(
            HTML(string=html, base_url=".").write_pdf(), content_type="application/pdf"
        )
        response["Content-Disposition"] = (
            f'inline; filename="saldos_detallado_{d.fecha_corte:%Y%m%d}.pdf"'
        )
        return response

    # =========================================================================
    # MÉTODOS DE VALIDACIÓN
    # =========================================================================

    @classmethod
    def _validar_fecha_corte(cls, fecha_corte: str) -> date:
        """Valida y convierte la fecha de corte.

        Raises:
            ValueError: Si el formato es inválido o la fecha es futura.
        """
        try:
            fecha_corte_obj = datetime.strptime(fecha_corte, "%Y-%m-%d").date()
        except ValueError:
            raise ValueError(_("Formato de fecha de corte inválido. Use YYYY-MM-DD"))

        if fecha_corte_obj > date.today():
            raise ValueError(
                _("La fecha de corte no puede ser mayor a la fecha actual")
            )

        return fecha_corte_obj

    @classmethod
    def _obtener_bodegas_validas(cls, bodegas_ids: List[int]):
        """Obtiene las bodegas válidas que manejan existencias.

        Raises:
            ValueError: Si no hay bodegas válidas.
        """
        bodegas_qs = (
            Bodega.objects.filter(
                id__in=bodegas_ids, maneja_existencias=True, activo=True
            )
            .only("id", "prefijo", "descripcion", "maneja_existencias", "activo")
            .order_by("prefijo")
        )

        if not bodegas_qs.exists():
            logger.warning(
                f"No se encontraron bodegas válidas para los IDs: {bodegas_ids}"
            )
            raise ValueError(
                "No se encontraron bodegas válidas que manejen existencias"
            )

        return bodegas_qs

    @classmethod
    def _obtener_productos_filtrados(
        cls,
        producto_id: Optional[int],
        grupos_ids: Optional[List[int]],
        subgrupos_ids: Optional[List[int]],
        tipos_inventarios_ids: Optional[List[int]],
        unidades_medida_ids: Optional[List[int]],
    ):
        """Obtiene los productos que cumplen con los filtros.

        Raises:
            ValueError: Si no hay productos válidos.
        """
        filtros = Q(activo=True, maneja_existencias=True)

        if producto_id:
            filtros &= Q(id=producto_id)
        else:
            if grupos_ids:
                filtros &= Q(grupo_id__in=grupos_ids)
            if subgrupos_ids:
                filtros &= Q(subgrupo_id__in=subgrupos_ids)
            if tipos_inventarios_ids:
                filtros &= Q(tipo_inventario_id__in=tipos_inventarios_ids)
            if unidades_medida_ids:
                filtros &= Q(unidad_medida_id__in=unidades_medida_ids)

        productos_qs = (
            Producto.objects.filter(filtros)
            .select_related("grupo", "subgrupo", "tipo_inventario", "unidad_medida")
            .prefetch_related("producto_precio")
            .only(
                "id",
                "codigo",
                "descripcion",
                "referencia",
                "costo_ultimo",
                "maneja_existencias",
                "activo",
                "grupo__descripcion",
                "subgrupo__descripcion",
                "tipo_inventario__descripcion",
                "unidad_medida__codigo",
                "unidad_medida__descripcion",
            )
            .order_by("descripcion")
        )

        if not productos_qs.exists():
            if producto_id:
                # Verificar si el producto existe pero está inactivo
                producto_inactivo = (
                    Producto.objects.filter(id=producto_id)
                    .only("id", "codigo", "descripcion", "activo")
                    .first()
                )
                if producto_inactivo and not producto_inactivo.activo:
                    logger.warning(
                        "Intento de acceso a producto inactivo: %s - %s",
                        producto_inactivo.codigo,
                        producto_inactivo.descripcion,
                    )
                    raise ValueError(
                        f"El producto '{producto_inactivo.codigo}' está inactivo"
                    )
                logger.error(f"No se encontró el producto con ID {producto_id}")
                raise ValueError(
                    f"No se encontró el producto con ID {producto_id} o está inactivo"
                )
            logger.warning(
                "Saldos detallado sin productos para filtros: grupos=%s, subgrupos=%s, "
                "tipos=%s, unidades=%s",
                grupos_ids,
                subgrupos_ids,
                tipos_inventarios_ids,
                unidades_medida_ids,
            )
            return Producto.objects.none()

        return productos_qs

    # =========================================================================
    # MÉTODOS DE CONSTRUCCIÓN DE DATOS
    # =========================================================================

    @classmethod
    def _mapa_comprometido_separados(
        cls,
        bodega_ids: List[int],
        producto_ids: List[int],
    ) -> Dict[tuple, Decimal]:
        """Cantidad comprometida activa por (bodega_id, producto_id)."""
        if not bodega_ids or not producto_ids:
            return {}
        from ewoa.inventory.constants.separado_constants import (
            EstadoInventarioCompromisoChoices,
        )
        from ewoa.inventory.models.separado import DocumentoInventarioCompromiso

        filas = (
            DocumentoInventarioCompromiso.objects.filter(
                bodega_id__in=bodega_ids,
                producto_id__in=producto_ids,
                estado=EstadoInventarioCompromisoChoices.ACTIVO,
            )
            .values("bodega_id", "producto_id")
            .annotate(total=Sum("cantidad"))
        )
        return {
            (int(r["bodega_id"]), int(r["producto_id"])): Decimal(str(r["total"] or 0))
            for r in filas
        }

    @classmethod
    def _construir_datos_por_bodega(
        cls,
        bodegas_qs,
        productos_qs,
        fecha_corte: date,
        es_ultimo_dia: bool,
        metodo_valorizacion: str,
        incluir_sin_existencias: bool,
        incluir_costos: bool = True,
        incluir_separado: bool = False,
        comprometido_map: Optional[Dict[tuple, Decimal]] = None,
    ) -> tuple:
        """Construye la estructura de datos agrupada por bodega.

        Returns:
            Tupla (bodegas_data, total_cantidad, total_costo).
        """
        bodegas_data = []
        total_cantidad = Decimal("0")
        total_costo = Decimal("0")
        comprometido_map = comprometido_map or {}

        for bodega in bodegas_qs:
            productos_data = []
            total_bod_cant = Decimal("0")
            total_bod_costo = Decimal("0")
            total_bod_comp = Decimal("0")
            total_bod_disp = Decimal("0")

            for producto in productos_qs:
                saldo_data = cls._calcular_saldo_a_fecha(
                    producto.id,
                    bodega.id,
                    fecha_corte,
                    es_ultimo_dia,
                    metodo_valorizacion,
                )

                saldo = saldo_data["saldo"]
                costo_total = saldo_data["costo_total"]
                costo_unitario = saldo_data["costo_unitario"]
                comprometido = Decimal("0")
                disponible = saldo
                if incluir_separado:
                    comprometido = comprometido_map.get(
                        (bodega.id, producto.id), Decimal("0")
                    )
                    disponible = saldo - comprometido

                if not incluir_sin_existencias and saldo == 0:
                    if not (incluir_separado and comprometido > 0):
                        continue

                fila = {
                    "codigo": producto.codigo,
                    "descripcion": producto.descripcion,
                    "referencia": producto.referencia or "",
                    "saldo": float(saldo),
                    "unidad_medida": (
                        producto.unidad_medida.codigo if producto.unidad_medida else ""
                    ),
                }
                if incluir_separado:
                    fila["comprometido_separado"] = float(comprometido)
                    fila["disponible"] = float(disponible)
                if incluir_costos:
                    fila["costo_unitario"] = float(costo_unitario)
                    fila["costo_total"] = float(costo_total)
                    margen = cls._margen_utilidad_pct(
                        producto, Decimal(str(costo_unitario))
                    )
                    fila["margen_utilidad"] = margen
                    fila["margen_utilidad_fmt"] = (
                        f"{formato_colombiano(margen, decimales=2)}%"
                        if margen is not None
                        else ""
                    )
                    total_bod_costo += costo_total

                productos_data.append(fila)
                total_bod_cant += saldo
                if incluir_separado:
                    total_bod_comp += comprometido
                    total_bod_disp += disponible

            if not productos_data:
                if incluir_sin_existencias:
                    bodegas_data.append(
                        {
                            "codigo": bodega.prefijo,
                            "nombre": bodega.descripcion,
                            "productos": [],
                            "total_cantidad": 0.0,
                            "total_costo": 0.0,
                            "sin_movimiento": True,
                        }
                    )
                continue

            bodegas_data.append(
                {
                    "codigo": bodega.prefijo,
                    "nombre": bodega.descripcion,
                    "productos": productos_data,
                    "total_cantidad": float(total_bod_cant),
                    "total_costo": float(total_bod_costo),
                    "sin_movimiento": False,
                }
            )
            if incluir_separado:
                bodegas_data[-1]["total_comprometido_separado"] = float(total_bod_comp)
                bodegas_data[-1]["total_disponible"] = float(total_bod_disp)
            total_cantidad += total_bod_cant
            total_costo += total_bod_costo

        return bodegas_data, total_cantidad, total_costo

    @staticmethod
    def _margen_utilidad_pct(
        producto: Producto, costo_unitario: Decimal
    ) -> Optional[float]:
        """Margen % = (precio venta - costo) / precio venta × 100 (sin IVA)."""
        precio_venta = producto.precio_venta_export
        if precio_venta is None or precio_venta <= 0:
            return None
        return float((precio_venta - costo_unitario) / precio_venta * Decimal("100"))

    @classmethod
    def _preparar_distribucion_bodegas(cls, bodegas_data: List[Dict]) -> List[Dict]:
        """
        Prepara los datos de distribución por bodega para el gráfico.
        """
        return [
            {
                "nombre": b["nombre"],
                "codigo": b["codigo"],
                "costo": b["total_costo"],
                "cantidad": b["total_cantidad"],
            }
            for b in bodegas_data
        ]

    # =========================================================================
    # MÉTODOS AUXILIARES: Obtención de datos comunes
    # =========================================================================

    @classmethod
    def _obtener_datos_empresa(cls, request) -> Dict:
        """
        Obtiene los datos de la empresa desde la sesión.
        """
        return DocumentoImpresionService.get_datos_empresa(request)

    @classmethod
    def _obtener_logo(cls, request) -> str:
        """
        Obtiene el logo de la empresa en formato base64.
        """
        return DocumentoImpresionService.get_logo(request)

    # =========================================================================
    # MÉTODOS DE FILTROS: Construcción de contexto para templates
    # =========================================================================

    @classmethod
    def _construir_filtros_display_saldos(
        cls,
        fecha_corte: date,
        bodegas_ids: List[int],
        producto_id: Optional[int],
        productos,
        grupos_ids: Optional[List[int]],
        subgrupos_ids: Optional[List[int]],
        tipos_inventarios_ids: Optional[List[int]],
        unidades_medida_ids: Optional[List[int]],
        metodo_valorizacion: str,
        incluir_costos: bool = True,
        incluir_sin_existencias: bool = False,
        incluir_separado: bool = False,
    ) -> Dict:
        """Construye los filtros para mostrar en el reporte PDF.

        Returns:
            Diccionario con filtros formateados para display.
        """

        def get_filtro_display(ids, model, label_todos="Todos"):
            """
            Retorna 'Todos/Todas' si se seleccionaron todos, o lista separada por comas.
            """
            if not ids:
                return None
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

        # Datos del producto específico
        p = productos.first() if producto_id and productos.exists() else None

        filtros = {
            "fecha_corte": fecha_corte.strftime("%Y-%m-%d"),
            "incluir_costos": "Sí" if incluir_costos else "No",
            "incluir_sin_existencias": "Sí" if incluir_sin_existencias else "No",
            "incluir_separado": "Sí" if incluir_separado else "No",
            "bodegas": get_filtro_display(bodegas_ids, Bodega, "Todas las bodegas"),
            "producto": f"{p.codigo} - {p.descripcion}" if p else None,
            "grupo": p.grupo.descripcion if p and p.grupo else None,
            "subgrupo": p.subgrupo.descripcion if p and p.subgrupo else None,
            "tipo_inventario": (
                p.tipo_inventario.descripcion if p and p.tipo_inventario else None
            ),
            "unidad_medida": (
                p.unidad_medida.descripcion if p and p.unidad_medida else None
            ),
            "grupos": (
                None
                if producto_id
                else get_filtro_display(grupos_ids, Grupo, "Todos los grupos")
            ),
            "subgrupos": (
                None
                if producto_id
                else get_filtro_display(subgrupos_ids, Subgrupo, "Todos los subgrupos")
            ),
            "tipos_inventario": (
                None
                if producto_id
                else get_filtro_display(
                    tipos_inventarios_ids, TipoDeInventario, "Todos los tipos"
                )
            ),
            "unidades_medida": (
                None
                if producto_id
                else get_filtro_display(
                    unidades_medida_ids, UnidadDeMedida, "Todas las unidades"
                )
            ),
        }
        if incluir_costos:
            filtros["metodo_valorizacion"] = cls.METODOS_VALORIZACION.get(
                metodo_valorizacion, metodo_valorizacion
            )
        return filtros

    # =========================================================================
    # MÉTODOS DE CÁLCULO: Saldos y valorización
    # =========================================================================

    @classmethod
    def _costo_promedio_reporte(
        cls,
        saldo: Decimal,
        costo_total_inventario: Decimal,
        costo_ultimo_producto: Decimal,
    ) -> tuple:
        """Costo promedio para informes.

        Si el producto no tiene costo último (0), no se infiere valor desde saldos
        históricos ni movimientos: la empresa no maneja costos.
        """
        if Decimal(str(costo_ultimo_producto or 0)) == 0:
            return Decimal("0"), Decimal("0")
        costo_total = Decimal(str(costo_total_inventario or 0))
        costo_unitario = (costo_total / saldo) if saldo != 0 else Decimal("0")
        return costo_unitario, costo_total

    @classmethod
    def _calcular_saldo_a_fecha(
        cls,
        producto_id: int,
        bodega_id: int,
        fecha_corte: date,
        es_ultimo_dia: bool,
        metodo_valorizacion: str,
    ) -> Dict:
        """Calcula el saldo de un producto en una bodega a una fecha de corte.

        Si es_ultimo_dia es True, usa directamente los saldos del periodo.
        Si no, obtiene saldos del periodo anterior y aplica los movimientos.

        Args:
            producto_id: ID del producto.
            bodega_id: ID de la bodega.
            fecha_corte: Fecha de corte para el cálculo.
            es_ultimo_dia: True si es el último día del mes.
            metodo_valorizacion: 'costo_promedio' o 'costo_ultimo'.

        Returns:
            Dict con 'saldo', 'costo_unitario' y 'costo_total'.
        """
        anio = fecha_corte.year
        mes = fecha_corte.month

        if es_ultimo_dia:
            return cls._saldo_ultimo_dia_mes(
                producto_id, bodega_id, anio, mes, metodo_valorizacion
            )
        else:
            return cls._saldo_intramensual(
                producto_id, bodega_id, fecha_corte, metodo_valorizacion
            )

    @classmethod
    def _saldo_ultimo_dia_mes(
        cls,
        producto_id: int,
        bodega_id: int,
        anio: int,
        mes: int,
        metodo_valorizacion: str,
    ) -> Dict:
        """Obtiene el saldo para el último día del mes (usa tabla SaldoProducto
        directamente).

        Args:
            producto_id: ID del producto.
            bodega_id: ID de la bodega.
            anio: Año del saldo.
            mes: Mes del saldo.
            metodo_valorizacion: 'costo_promedio' o 'costo_ultimo'.

        Returns:
            Dict con saldo, costo_unitario y costo_total.
        """
        saldo_qs = (
            SaldoProducto.objects.filter(
                producto_id=producto_id, bodega_id=bodega_id, anio=anio, mes=mes
            )
            .only("saldo_total", "costo_total", "ultimo_costo")
            .first()
        )

        if not saldo_qs:
            return {
                "saldo": Decimal("0"),
                "costo_unitario": Decimal("0"),
                "costo_total": Decimal("0"),
            }

        saldo = Decimal(str(saldo_qs.saldo_total))
        producto = Producto.objects.filter(id=producto_id).only("costo_ultimo").first()
        costo_ultimo = (
            Decimal(str(producto.costo_ultimo or 0)) if producto else Decimal("0")
        )

        if metodo_valorizacion == "costo_ultimo":
            # Fórmula: Costo Total = Saldo × Costo Último del Producto
            costo_unitario = costo_ultimo
            costo_total = saldo * costo_unitario
        else:
            costo_unitario, costo_total = cls._costo_promedio_reporte(
                saldo, saldo_qs.costo_total or 0, costo_ultimo
            )

        return {
            "saldo": saldo,
            "costo_unitario": costo_unitario,
            "costo_total": costo_total,
        }

    @classmethod
    def _obtener_saldo_base(
        cls,
        producto_id: int,
        bodega_id: int,
        anio: int,
        mes: int,
    ) -> tuple:
        """Obtiene el saldo base buscando el último mes con datos disponible.

        Si el mes anterior inmediato no tiene registro en SaldoProducto,
        busca hacia atrás hasta encontrar el último mes con datos y luego
        aplica los movimientos de los meses intermedios (brecha).

        Args:
            producto_id: ID del producto.
            bodega_id: ID de la bodega.
            anio: Año del mes de corte.
            mes: Mes del corte (se busca el saldo anterior a este mes).

        Returns:
            Tupla (saldo, valor_inventario, fecha_desde, ultimo_costo).
            fecha_desde indica desde qué fecha se deben aplicar movimientos.
        """
        # Intentar mes anterior inmediato
        mes_anterior = 12 if mes == 1 else mes - 1
        anio_anterior = anio - 1 if mes == 1 else anio

        saldo_qs = (
            SaldoProducto.objects.filter(
                producto_id=producto_id,
                bodega_id=bodega_id,
                anio=anio_anterior,
                mes=mes_anterior,
            )
            .only("saldo_total", "costo_total", "ultimo_costo")
            .first()
        )

        if saldo_qs:
            return (
                Decimal(str(saldo_qs.saldo_total)),
                Decimal(str(saldo_qs.costo_total)),
                date(anio, mes, 1),
                Decimal(str(saldo_qs.ultimo_costo or 0)),
            )

        ultimo_saldo = (
            SaldoProducto.objects.filter(
                producto_id=producto_id,
                bodega_id=bodega_id,
            )
            .filter(Q(anio__lt=anio) | Q(anio=anio, mes__lt=mes))
            .order_by("-anio", "-mes")
            .only("anio", "mes", "saldo_total", "costo_total", "ultimo_costo")
            .first()
        )

        if ultimo_saldo:
            mes_siguiente = ultimo_saldo.mes + 1
            anio_siguiente = ultimo_saldo.anio
            if mes_siguiente > 12:
                mes_siguiente = 1
                anio_siguiente += 1
            return (
                Decimal(str(ultimo_saldo.saldo_total)),
                Decimal(str(ultimo_saldo.costo_total)),
                date(anio_siguiente, mes_siguiente, 1),
                Decimal(str(ultimo_saldo.ultimo_costo or 0)),
            )

        return (Decimal("0"), Decimal("0"), date(anio, mes, 1), Decimal("0"))

    @classmethod
    def _saldo_intramensual(
        cls,
        producto_id: int,
        bodega_id: int,
        fecha_corte: date,
        metodo_valorizacion: str,
    ) -> Dict:
        """Calcula el saldo para una fecha dentro del mes (aplica movimientos al saldo
        base).

        Busca el último mes con saldo disponible (no solo el mes anterior inmediato)
        para manejar brechas en la tabla SaldoProducto. Aplica los movimientos
        desde el siguiente mes al último con datos hasta la fecha de corte.

        Args:
            producto_id: ID del producto.
            bodega_id: ID de la bodega.
            fecha_corte: Fecha de corte para el cálculo.
            metodo_valorizacion: 'costo_promedio' o 'costo_ultimo'.

        Returns:
            Dict con saldo, costo_unitario y costo_total.
        """
        anio = fecha_corte.year
        mes = fecha_corte.month

        # Obtener saldo base con búsqueda hacia atrás (maneja brechas de meses)
        saldo, valor_inventario, fecha_desde, _ultimo_costo_saldo = (
            cls._obtener_saldo_base(producto_id, bodega_id, anio, mes)
        )

        # Aplicar movimientos desde fecha_desde hasta la fecha de corte
        filtros = Q(
            producto_id=producto_id,
            documento__fecha__gte=fecha_desde,
            documento__fecha__lte=fecha_corte,
            documento__tipo_de_documento__afecta_inventario=True,
        )
        filtros &= Q(bodega_id=bodega_id) | Q(bodega_destino_id=bodega_id)

        items = (
            DocumentoItem.objects.filter(filtros)
            .select_related("documento", "documento__tipo_de_documento")
            .only(
                "id",
                "cantidad",
                "costo_total",
                "costo_unitario",
                "traslado_costo_total",
                "bodega_id",
                "bodega_destino_id",
                "documento__fecha",
                "documento__tipo_de_documento__naturaleza",
                "documento__tipo_de_documento__clase_documento",
                "documento__tipo_de_documento__toma_costo_promedio",
            )
            .order_by("documento__fecha", "id")
        )

        for item in items:
            saldo, valor_inventario = cls._aplicar_movimiento(
                item, bodega_id, saldo, valor_inventario
            )

        producto = Producto.objects.filter(id=producto_id).only("costo_ultimo").first()
        costo_ultimo = (
            Decimal(str(producto.costo_ultimo or 0)) if producto else Decimal("0")
        )

        if metodo_valorizacion == "costo_ultimo":
            costo_unitario = costo_ultimo
            costo_total = saldo * costo_unitario
        else:
            costo_unitario, costo_total = cls._costo_promedio_reporte(
                saldo, valor_inventario, costo_ultimo
            )

        return {
            "saldo": saldo,
            "costo_unitario": costo_unitario,
            "costo_total": costo_total,
        }

    @classmethod
    def _aplicar_movimiento(
        cls,
        item,
        bodega_id: int,
        saldo: Decimal,
        valor_inventario: Decimal,
    ) -> tuple:
        """Aplica un movimiento de documento al saldo y valor de inventario.

        Utiliza los métodos del modelo DocumentoItem para clasificar movimientos:
        - es_entrada(): Entrada de inventario (+Saldo, +Valor)
        - es_salida(): Salida de inventario (-Saldo, -Valor)
        - es_traslado(): Movimiento entre bodegas

        Returns:
            Tupla (saldo_actualizado, valor_inventario_actualizado).
        """
        cantidad = Decimal(str(item.cantidad or 0))
        costo_item = Decimal(str(item.costo_total or 0))
        costo_unitario_item = Decimal(str(getattr(item, "costo_unitario", None) or 0))
        tipo_doc = item.documento.tipo_de_documento if item.documento else None
        if tipo_doc is not None and not tipo_doc.afecta_inventario:
            return saldo, valor_inventario

        # Usar métodos del modelo TipoDocumento para clasificar el movimiento
        es_traslado = (
            tipo_doc.es_traslado()
            if tipo_doc
            else (item.bodega_id and item.bodega_destino_id)
        )

        if es_traslado:
            # Traslado: origen pierde saldo/valor; destino gana saldo/valor
            if item.bodega_id == bodega_id:
                # Salida de esta bodega: alinear con procedure (promedio si aplica)
                costo_salida = cls._costo_delta_salida(
                    tipo_doc,
                    cantidad,
                    costo_item,
                    costo_unitario_item,
                    saldo,
                    valor_inventario,
                )
                saldo -= cantidad
                valor_inventario -= costo_salida
            if item.bodega_destino_id == bodega_id:
                # Entrada a esta bodega (usar traslado_costo_total)
                traslado_costo = Decimal(str(item.traslado_costo_total or 0))
                saldo += cantidad
                valor_inventario += traslado_costo
        elif tipo_doc and tipo_doc.es_entrada():
            # Fórmula entrada: Saldo += Cantidad; Valor += Costo
            saldo += cantidad
            valor_inventario += costo_item
        elif tipo_doc and tipo_doc.es_salida():
            # Igual que el trigger: salidas con costo promedio usan valor/cantidad
            costo_salida = cls._costo_delta_salida(
                tipo_doc,
                cantidad,
                costo_item,
                costo_unitario_item,
                saldo,
                valor_inventario,
            )
            saldo -= cantidad
            valor_inventario -= costo_salida
        else:
            # Movimiento sin clasificar, registrar advertencia
            logger.warning(
                "Movimiento sin clasificar encontrado: DocumentoItem ID %s, "
                "TipoDoc: %s",
                item.id,
                tipo_doc,
            )

        return saldo, valor_inventario

    @classmethod
    def _costo_delta_salida(
        cls,
        tipo_doc,
        cantidad: Decimal,
        costo_item: Decimal,
        costo_unitario_item: Decimal,
        saldo: Decimal,
        valor_inventario: Decimal,
    ) -> Decimal:
        """
        Costo a descontar en una salida, alineado con procedimiento_saldo_producto:
        - Si no toma promedio y hay costo unitario en el ítem → usar ese.
        - Si no, costo promedio = valor_inventario / saldo.
        """
        toma_promedio = True
        if tipo_doc is not None:
            toma_promedio = bool(getattr(tipo_doc, "toma_costo_promedio", True))

        if (not toma_promedio) and costo_unitario_item > 0:
            return cantidad * costo_unitario_item

        if saldo != 0:
            costo_unitario = valor_inventario / saldo
        else:
            costo_unitario = Decimal("0")

        if costo_unitario == 0 and costo_unitario_item > 0:
            costo_unitario = costo_unitario_item
        if costo_unitario == 0 and costo_item != 0 and cantidad != 0:
            return costo_item

        return cantidad * costo_unitario

    # =========================================================================
    # MÉTODOS DE GRÁFICOS: Generación de datos para visualización
    # =========================================================================

    @classmethod
    def _calcular_arc_path(
        cls,
        angulo_inicio: float,
        angulo_fin: float,
        radio: int = 40,
        cx: int = 50,
        cy: int = 50,
    ) -> str:
        """Genera el path SVG para un arco de dona.

        Args:
            angulo_inicio: Ángulo de inicio en grados.
            angulo_fin: Ángulo final en grados.
            radio: Radio del arco.
            cx, cy: Centro del círculo.

        Returns:
            String con el path SVG del arco.
        """
        start_rad = math.radians(angulo_inicio - 90)
        end_rad = math.radians(angulo_fin - 90)
        x1, y1 = cx + radio * math.cos(start_rad), cy + radio * math.sin(start_rad)
        x2, y2 = cx + radio * math.cos(end_rad), cy + radio * math.sin(end_rad)
        large_arc = 1 if (angulo_fin - angulo_inicio) > 180 else 0
        return (
            f"M {x1:.2f} {y1:.2f} A {radio} {radio} 0 {large_arc} 1 {x2:.2f} {y2:.2f}"
        )

    @classmethod
    def _agregar_datos_grafico(
        cls, items: List[Dict], total: float, campo_valor: str = "cantidad"
    ):
        """Agrega datos de gráfico (porcentaje, arc_path, colores) a cada item.

        Args:
            items: Lista de items a procesar.
            total: Total para calcular porcentajes.
            campo_valor: Nombre del campo con el valor numérico.
        """
        angulo_acumulado = 0

        for i, item in enumerate(items):
            valor = item.get(campo_valor, 0)
            porcentaje = (valor / float(total) * 100) if total > 0 else 0
            angulo_segmento = min((porcentaje / 100) * 360, 359.9)
            angulo_fin = angulo_acumulado + angulo_segmento

            item["porcentaje"] = round(porcentaje, 1)
            item["arc_path"] = cls._calcular_arc_path(angulo_acumulado, angulo_fin)

            # Asignar colores de la paleta
            paleta = cls.PALETA_COLORES[i % len(cls.PALETA_COLORES)]
            item["color"] = paleta["principal"]
            item["color_oscuro"] = paleta["oscuro"]
            item["color_claro"] = paleta["claro"]
            item["color_gradiente"] = paleta["gradiente"]
            item["bg_light"] = paleta["bg_light"]
            item["bg_dark"] = paleta["bg_dark"]

            angulo_acumulado = angulo_fin
