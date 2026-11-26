"""
Kardex Detallado Service
========================
Genera el informe PDF del Kardex Detallado para un producto específico.

Este servicio proporciona:
- Exportación de movimientos de inventario de un producto a PDF.
- Cálculo de saldos iniciales/finales por periodo.
- Agrupación de movimientos por mes/año.
- Estadísticas de entradas/salidas y variaciones.

Utilidades reutilizadas:
- formatters.formato_colombiano: Para formatear números en formato colombiano.
- date_utils: Para validación robusta de fechas/periodos.

Mejoras aplicadas:
- Dataclasses para estructuras de datos tipadas.
- Optimización de queries con .only() y select_related.
- Logging comprehensivo para depuración y auditoría.
- Validación de periodos con manejo de errores.
- Uso de métodos del modelo TipoDocumento para clasificación de movimientos.
"""

import calendar
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Dict, List, Optional

from django.db.models import Q, Sum
from django.http import FileResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import DocumentoItem, SaldoProducto
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)


# =============================================================================
# DATACLASSES: Estructuras de datos tipadas
# =============================================================================


@dataclass
class MovimientoDetalladoDTO:
    """
    Representa un movimiento individual en el Kardex Detallado (Data Transfer Object).

    Attributes:
        fecha: Fecha del movimiento formateada.
        consecutivo: Código y número del documento.
        numero_documento: Documento externo o número.
        descripcion: Descripción del tipo de documento.
        bodega_origen: Código de la bodega origen.
        bodega_destino: Código de la bodega destino.
        entrada: Cantidad de entrada (None si es salida).
        salida: Cantidad de salida (None si es entrada).
        saldo: Saldo después del movimiento.
        mostrar_origen: Si debe mostrar columna de bodega origen.
        mostrar_destino: Si debe mostrar columna de bodega destino.
    """

    fecha: str
    consecutivo: str
    numero_documento: str
    descripcion: str
    bodega_origen: str
    bodega_destino: str
    entrada: Optional[float]
    salida: Optional[float]
    saldo: float
    mostrar_origen: bool = True
    mostrar_destino: bool = False

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {
            "fecha": self.fecha,
            "consecutivo": self.consecutivo,
            "numero_documento": self.numero_documento,
            "descripcion": self.descripcion,
            "bodega_origen": self.bodega_origen,
            "bodega_destino": self.bodega_destino,
            "entrada": self.entrada,
            "salida": self.salida,
            "saldo": self.saldo,
            "mostrar_origen": self.mostrar_origen,
            "mostrar_destino": self.mostrar_destino,
        }


@dataclass
class DistribucionBodegaDTO:
    """
    Distribución de saldo por bodega para gráficos (Data Transfer Object).

    Attributes:
        nombre: Nombre de la bodega.
        codigo: Código/prefijo de la bodega.
        cantidad: Cantidad de productos en la bodega.
    """

    nombre: str
    codigo: str
    cantidad: float

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {"nombre": self.nombre, "codigo": self.codigo, "cantidad": self.cantidad}


@dataclass
class PeriodoKardexDTO:
    """
    Representa un periodo (mes/año) con sus movimientos y totales (Data Transfer Object).

    Attributes:
        anio: Año del periodo.
        mes: Mes del periodo.
        movimientos: Lista de movimientos del periodo.
        total_entradas: Total de entradas del periodo.
        total_salidas: Total de salidas del periodo.
    """

    anio: int
    mes: int
    movimientos: List[Dict] = field(default_factory=list)
    total_entradas: Decimal = field(default_factory=lambda: Decimal("0"))
    total_salidas: Decimal = field(default_factory=lambda: Decimal("0"))


@dataclass
class KardexDetalladoParamsDTO:
    """
    Parámetros de entrada para generar el Kardex Detallado (Data Transfer Object).

    Attributes:
        producto_id: ID del producto a reportar.
        periodo_desde: Diccionario {'anio': int, 'mes': int} para inicio.
        periodo_hasta: Diccionario {'anio': int, 'mes': int} para fin.
        bodegas_ids: Lista de IDs de bodegas a filtrar (opcional).
        tipos_documento_ids: Lista de IDs de tipos de documento (opcional).
    """

    producto_id: int
    periodo_desde: Optional[Dict[str, int]] = None
    periodo_hasta: Optional[Dict[str, int]] = None
    bodegas_ids: Optional[List[int]] = None
    tipos_documento_ids: Optional[List[int]] = None


@dataclass
class KardexDetalladoDatosDTO:
    """
    Datos calculados del Kardex Detallado, compartidos entre exportadores (PDF, Excel).

    Centraliza toda la lógica de cálculo para evitar duplicación entre formatos
    de exportación (DRY). Cada exportador solo se encarga de la presentación.
    """

    producto: object  # Producto Django model instance
    periodos: List[Dict]
    filtros: Dict
    empresa: Dict
    saldo_inicial: float
    saldo_final_periodo: float
    saldo_final: float
    total_entradas: float
    total_salidas: float
    total_transacciones: int
    pct_entradas: float
    pct_salidas: float
    variacion: float
    pct_variacion: float
    pct_variacion_fmt: str
    tarifa_iva: float
    num_periodos: int
    periodos_badge_fmt: str


class KardexDetalladoService:
    """
    Servicio para generar informes del Kardex Detallado (PDF) y proporcionar
    datos calculados para otros formatos de exportación.

    Muestra los movimientos de UN producto específico, agrupados por periodo,
    incluyendo saldos, entradas, salidas y estadísticas de variación.

    Arquitectura (Separation of Concerns):
    - ``calcular_datos()``: Método centralizado que ejecuta toda la lógica de
      negocio (query, cálculos, DTOs, totales, estadísticas). Usado por PDF y Excel.
    - ``generar_pdf()``: Genera el PDF consumiendo los datos de calcular_datos().
    - Exportadores externos (como Excel) también consumen calcular_datos() para
      garantizar consistencia entre formatos.
    """

    # =========================================================================
    # CÁLCULO COMÚN: Datos compartidos entre PDF y Excel
    # =========================================================================

    @classmethod
    def calcular_datos(
        cls,
        request,
        params: KardexDetalladoParamsDTO,
    ) -> KardexDetalladoDatosDTO:
        """
        Calcula todos los datos del Kardex Detallado para un producto.

        Centraliza la obtención del producto, cálculo de saldos, movimientos,
        totales y estadísticas. Usado tanto por el exportador PDF como el Excel.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con parámetros de filtrado.

        Returns:
            KardexDetalladoDatosDTO con todos los datos calculados.

        Raises:
            ValueError: Si el producto no existe.
        """
        # --- Obtener producto (optimizado con .only()) ---
        try:
            producto = (
                Producto.objects.select_related("grupo", "tarifa_iva")
                .only(
                    "id",
                    "codigo",
                    "descripcion",
                    "referencia",
                    "activo",
                    "grupo__id",
                    "grupo__descripcion",
                    "tarifa_iva__id",
                    "tarifa_iva__porcentaje",
                )
                .get(id=params.producto_id)
            )
        except Producto.DoesNotExist:
            logger.error(
                f"Intento de generar Kardex Detallado para producto inexistente: ID={params.producto_id}"
            )
            raise ValueError(f"Producto con ID {params.producto_id} no encontrado")

        if not producto.activo:
            logger.warning(
                f"Generando Kardex Detallado para producto inactivo: "
                f"ID={params.producto_id}, Código={producto.codigo}, Descripción={producto.descripcion}"
            )

        # --- Calcular saldos del periodo ---
        # CORRECCIÓN H-002: El saldo inicial debe ser del mes ANTERIOR al periodo_desde
        # El saldo_final_periodo es el saldo del mes de periodo_hasta (para mostrar en el PDF)
        saldo_inicial = cls._kardex_saldo_mes_anterior(
            params.producto_id, params.periodo_desde, params.bodegas_ids
        )
        saldo_final_periodo = cls._kardex_saldo_periodo(
            params.producto_id, params.periodo_hasta, params.bodegas_ids
        )

        # --- Obtener movimientos agrupados por periodo ---
        periodos = cls._kardex_movimientos_por_periodo(
            params.producto_id,
            params.periodo_desde,
            params.periodo_hasta,
            params.bodegas_ids,
            params.tipos_documento_ids,
            saldo_inicial,
        )

        # --- Calcular totales y estadísticas ---
        total_entradas = sum(p["total_entradas"] for p in periodos)
        total_salidas = sum(p["total_salidas"] for p in periodos)
        saldo_final = saldo_inicial + total_entradas - total_salidas
        total_transacciones = sum(len(p["movimientos"]) for p in periodos)
        total_mov = total_entradas + total_salidas

        pct_entradas = (
            round(total_entradas / total_mov * 100, 1) if total_mov > 0 else 0
        )
        pct_salidas = round(total_salidas / total_mov * 100, 1) if total_mov > 0 else 0

        variacion = saldo_final - saldo_inicial
        pct_variacion = (
            round(variacion / saldo_inicial * 100, 1)
            if saldo_inicial > 0
            else (100 if saldo_final > 0 else 0)
        )
        pct_variacion_fmt = (
            f"+{pct_variacion}%" if variacion >= 0 else f"{pct_variacion}%"
        )

        num_periodos = len(periodos)
        periodos_badge_fmt = (
            f"{num_periodos} periodo"
            if num_periodos == 1
            else f"{num_periodos} periodos"
        )

        tarifa_iva = (
            float(producto.tarifa_iva.porcentaje or 0) if producto.tarifa_iva else 0
        )

        filtros = cls._kardex_filtros_context(
            params.periodo_desde,
            params.periodo_hasta,
            params.bodegas_ids,
            params.tipos_documento_ids,
        )

        empresa = cls._obtener_datos_empresa(request)

        return KardexDetalladoDatosDTO(
            producto=producto,
            periodos=periodos,
            filtros=filtros,
            empresa=empresa,
            saldo_inicial=saldo_inicial,
            saldo_final_periodo=saldo_final_periodo,
            saldo_final=saldo_final,
            total_entradas=total_entradas,
            total_salidas=total_salidas,
            total_transacciones=total_transacciones,
            pct_entradas=pct_entradas,
            pct_salidas=pct_salidas,
            variacion=variacion,
            pct_variacion=pct_variacion,
            pct_variacion_fmt=pct_variacion_fmt,
            tarifa_iva=tarifa_iva,
            num_periodos=num_periodos,
            periodos_badge_fmt=periodos_badge_fmt,
        )

    # =========================================================================
    # MÉTODO PRINCIPAL: Exportación a PDF
    # =========================================================================

    @classmethod
    def export_kardex_detallado_pdf(
        cls,
        request,
        params: KardexDetalladoParamsDTO,
    ) -> FileResponse:
        """
        Exporta el Kardex Detallado de un producto a PDF.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado y configuración.

        Returns:
            FileResponse con el PDF generado.

        Raises:
            ValueError: Si el producto no existe.
        """
        # --- Calcular todos los datos del Kardex Detallado (uso compartido con Excel) ---
        d = cls.calcular_datos(request, params)

        # --- Datos exclusivos del PDF ---
        logo_ctx = DocumentoImpresionService.get_logo_context(request)

        distribucion_bodegas = cls._calcular_distribucion_bodegas(
            params.producto_id, params.periodo_hasta, params.bodegas_ids
        )

        tarifa_iva_display = (
            int(d.tarifa_iva)
            if d.tarifa_iva == int(d.tarifa_iva)
            else round(d.tarifa_iva, 2)
        )

        # --- Construir contexto para el template ---
        context = {
            "empresa": d.empresa,
            **logo_ctx,
            "producto": {
                "codigo": d.producto.codigo,
                "descripcion": d.producto.descripcion,
                "ubicacion": d.producto.referencia or "",
                "grupo": d.producto.grupo.descripcion if d.producto.grupo else "-",
                "tarifa_iva": tarifa_iva_display,
            },
            "periodos": d.periodos,
            "saldo_inicial_periodo_fmt": formato_colombiano(d.saldo_inicial),
            "saldo_inicial_longitud": len(formato_colombiano(d.saldo_inicial)),
            "saldo_final_periodo_fmt": formato_colombiano(d.saldo_final_periodo),
            "saldo_final_longitud": len(formato_colombiano(d.saldo_final)),
            "total_entradas_fmt": formato_colombiano(d.total_entradas),
            "total_entradas_longitud": len(formato_colombiano(d.total_entradas)),
            "total_salidas_fmt": formato_colombiano(d.total_salidas),
            "total_salidas_longitud": len(formato_colombiano(d.total_salidas)),
            "saldo_final_fmt": formato_colombiano(d.saldo_final),
            "total_transacciones": d.total_transacciones,
            "fecha_generacion": datetime.now(),
            "filtros": d.filtros,
            "total_entradas": d.total_entradas,
            "total_salidas": d.total_salidas,
            "porcentaje_entradas": d.pct_entradas,
            "porcentaje_salidas": d.pct_salidas,
            "variacion_saldo": d.variacion,
            "porcentaje_variacion": d.pct_variacion,
            "porcentaje_variacion_fmt": d.pct_variacion_fmt,
            "distribucion_bodegas": distribucion_bodegas,
            "total_bodegas": len(distribucion_bodegas),
            "periodos_badge_fmt": d.periodos_badge_fmt,
        }

        # --- Generar PDF ---
        html = render_to_string("pdf_templates/kardex_detallado.html", context)
        pdf_bytes = HTML(string=html).write_pdf()

        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="kardex_{d.producto.codigo}_{date.today():%Y%m%d}.pdf"'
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
    def _calcular_distribucion_bodegas(
        cls,
        producto_id: int,
        periodo_hasta: Optional[Dict[str, int]],
        bodegas_ids: Optional[List[int]],
    ) -> List[Dict]:
        """
        Calcula la distribución de saldos por bodega para gráficos.

        Optimización: Solo carga campos necesarios para el reporte.

        Returns:
            Lista de dicts con nombre, código y cantidad por bodega.
        """
        distribucion = []
        if not bodegas_ids:
            return distribucion

        # Optimización: solo cargar campos necesarios
        bodegas_qs = (
            Bodega.objects.filter(
                id__in=bodegas_ids, maneja_existencias=True, activo=True
            )
            .only("id", "descripcion", "prefijo")
            .order_by("descripcion")
        )

        for bodega in bodegas_qs:
            saldo_bodega = cls._kardex_saldo_periodo(
                producto_id, periodo_hasta, [bodega.id]
            )
            if saldo_bodega > 0:
                dist_bodega = DistribucionBodegaDTO(
                    nombre=bodega.descripcion,
                    codigo=bodega.prefijo,
                    cantidad=saldo_bodega,
                )
                distribucion.append(dist_bodega.to_dict())

        return distribucion

    # =========================================================================
    # MÉTODOS DE CÁLCULO: Saldos y movimientos
    # =========================================================================

    @classmethod
    def _kardex_saldo_periodo(
        cls,
        producto_id: int,
        periodo: Optional[Dict[str, int]],
        bodegas_ids: Optional[List[int]] = None,
    ) -> float:
        """
        Obtiene el saldo del producto desde SaldoProducto para un periodo.

        Fórmula: Saldo Total = Suma de saldos en todas las bodegas seleccionadas
        para el producto y periodo especificado.

        Args:
            producto_id: ID del producto.
            periodo: Diccionario {'anio': int, 'mes': int}.
            bodegas_ids: Lista de IDs de bodegas (opcional).

        Returns:
            Saldo total del producto en el periodo.
        """
        if not periodo or not periodo.get("anio") or not periodo.get("mes"):
            return 0.0

        filtros = Q(producto_id=producto_id, anio=periodo["anio"], mes=periodo["mes"])
        if bodegas_ids:
            filtros &= Q(bodega_id__in=bodegas_ids)

        resultado = SaldoProducto.objects.filter(filtros).aggregate(
            total=Sum("saldo_total")
        )
        return float(resultado["total"] or 0)

    @classmethod
    def _kardex_saldo_mes_anterior(
        cls,
        producto_id: int,
        periodo_desde: Optional[Dict[str, int]],
        bodegas_ids: Optional[List[int]] = None,
    ) -> float:
        """
        Obtiene el saldo inicial para el Kardex, buscando el último saldo conocido
        ANTES del periodo_desde.

        CORRECCIÓN H-003: Cuando no hay registro de saldo en el mes inmediatamente
        anterior (porque no hubo movimientos), el sistema debe buscar el último
        saldo registrado antes del periodo consultado.

        Ejemplo:
        - Si consultamos febrero 2026 y no hay registro en enero 2026,
          pero sí hay en diciembre 2025, debe devolver el saldo de diciembre.

        Args:
            producto_id: ID del producto.
            periodo_desde: Diccionario {'anio': int, 'mes': int} para el periodo desde.
            bodegas_ids: Lista de IDs de bodegas (opcional).

        Returns:
            Saldo total del producto antes del periodo_desde.
        """
        if (
            not periodo_desde
            or not periodo_desde.get("anio")
            or not periodo_desde.get("mes")
        ):
            return 0.0

        anio = periodo_desde["anio"]
        mes = periodo_desde["mes"]

        # Construir filtro para buscar saldos ANTES del periodo_desde
        # Condición: (anio < año_desde) OR (anio = año_desde AND mes < mes_desde)
        filtros = Q(producto_id=producto_id) & (
            Q(anio__lt=anio) | Q(anio=anio, mes__lt=mes)
        )
        if bodegas_ids:
            filtros &= Q(bodega_id__in=bodegas_ids)

        # Buscar el último periodo con saldo registrado antes de periodo_desde
        # Agrupamos por año/mes para encontrar el más reciente
        ultimo_saldo = (
            SaldoProducto.objects.filter(filtros)
            .order_by("-anio", "-mes")
            .values("anio", "mes")
            .first()
        )

        if not ultimo_saldo:
            # No hay saldo registrado antes del periodo solicitado
            return 0.0

        # Obtener la suma de saldos del último periodo encontrado
        filtros_periodo = Q(
            producto_id=producto_id, anio=ultimo_saldo["anio"], mes=ultimo_saldo["mes"]
        )
        if bodegas_ids:
            filtros_periodo &= Q(bodega_id__in=bodegas_ids)

        resultado = SaldoProducto.objects.filter(filtros_periodo).aggregate(
            total=Sum("saldo_total")
        )
        return float(resultado["total"] or 0)

    @classmethod
    def _kardex_movimientos_por_periodo(
        cls,
        producto_id: int,
        periodo_desde: Optional[Dict[str, int]],
        periodo_hasta: Optional[Dict[str, int]],
        bodegas_ids: Optional[List[int]],
        tipos_documento_ids: Optional[List[int]],
        saldo_inicial: float,
    ) -> List[Dict]:
        """
        Obtiene movimientos de inventario agrupados por periodo (año/mes).

        Proceso:
        1. Filtra movimientos del producto en el rango de periodos
        2. Agrupa por año/mes usando clave "YYYY-MM"
        3. Calcula saldo acumulativo a través de todos los movimientos
        4. Aplica lógica especial para traslados (afectan origen y destino)
        5. Usa métodos del modelo TipoDocumento para clasificar movimientos:
           - es_entrada(): Identifica entradas (compras, devoluciones)
           - es_salida(): Identifica salidas (ventas, consumos)
           - es_traslado(): Identifica traslados entre bodegas

        Optimización: Un solo query con select_related para evitar N+1.

        Args:
            producto_id: ID del producto.
            periodo_desde: Periodo inicial {'anio': int, 'mes': int}.
            periodo_hasta: Periodo final {'anio': int, 'mes': int}.
            bodegas_ids: Lista de IDs de bodegas a filtrar.
            tipos_documento_ids: Lista de IDs de tipos de documento.
            saldo_inicial: Saldo inicial para cálculo acumulativo.

        Returns:
            Lista de periodos con movimientos, entradas y salidas.
        """
        # --- Construir filtros de consulta ---
        filtros = Q(
            producto_id=producto_id,
            documento__tipo_de_documento__afecta_inventario=True,
        )
        if bodegas_ids:
            filtros &= Q(bodega_id__in=bodegas_ids) | Q(
                bodega_destino_id__in=bodegas_ids
            )
        if tipos_documento_ids:
            filtros &= Q(documento__tipo_de_documento_id__in=tipos_documento_ids)

        # Filtros de fecha
        if periodo_desde and periodo_desde.get("anio") and periodo_desde.get("mes"):
            filtros &= Q(
                documento__fecha__gte=date(
                    periodo_desde["anio"], periodo_desde["mes"], 1
                )
            )
        if periodo_hasta and periodo_hasta.get("anio") and periodo_hasta.get("mes"):
            ultimo_dia = calendar.monthrange(
                periodo_hasta["anio"], periodo_hasta["mes"]
            )[1]
            filtros &= Q(
                documento__fecha__lte=date(
                    periodo_hasta["anio"], periodo_hasta["mes"], ultimo_dia
                )
            )

        # --- Consultar items de documento (optimizado con select_related) ---
        items = (
            DocumentoItem.objects.filter(filtros)
            .select_related(
                "documento", "documento__tipo_de_documento", "bodega", "bodega_destino"
            )
            .order_by("documento__fecha", "documento__created_at")
        )

        # --- Agrupar movimientos por periodo ---
        periodos_dict: Dict[str, PeriodoKardexDTO] = {}
        saldo = Decimal(str(saldo_inicial))

        for item in items:
            doc = item.documento
            tipo_doc = doc.tipo_de_documento
            key = f"{doc.fecha.year}-{doc.fecha.month:02d}"

            # Inicializar periodo si no existe
            if key not in periodos_dict:
                periodos_dict[key] = PeriodoKardexDTO(
                    anio=doc.fecha.year,
                    mes=doc.fecha.month,
                )

            cantidad = Decimal(str(item.cantidad or 0))
            consecutivo = (
                f"{tipo_doc.codigo}-{doc.numero_documento}"
                if tipo_doc and tipo_doc.codigo
                else str(doc.numero_documento or doc.id)
            )

            # --- Usar métodos del modelo TipoDocumento para clasificación ---
            es_traslado = (
                tipo_doc.es_traslado()
                if tipo_doc
                else (item.bodega and item.bodega_destino)
            )

            # --- Procesar traslados (afectan origen y destino) ---
            if es_traslado:
                saldo = cls._procesar_movimiento_traslado(
                    item,
                    doc,
                    tipo_doc,
                    cantidad,
                    consecutivo,
                    bodegas_ids,
                    periodos_dict,
                    key,
                    saldo,
                )
            else:
                # --- Procesar movimiento normal (entrada o salida) ---
                # Usar método del modelo para clasificar entrada/salida
                es_entrada = tipo_doc.es_entrada() if tipo_doc else False
                saldo += cantidad if es_entrada else -cantidad
                periodo_actual = periodos_dict[key]

                if es_entrada:
                    periodo_actual.total_entradas += cantidad
                else:
                    periodo_actual.total_salidas += cantidad

                movimiento = MovimientoDetalladoDTO(
                    fecha=doc.fecha.strftime("%Y/%m/%d"),
                    consecutivo=consecutivo,
                    numero_documento=doc.documento_externo
                    or str(doc.numero_documento or ""),
                    descripcion=tipo_doc.descripcion if tipo_doc else "",
                    bodega_origen=item.bodega.prefijo if item.bodega else "",
                    bodega_destino="",
                    entrada=float(cantidad) if es_entrada else None,
                    salida=float(cantidad) if not es_entrada else None,
                    saldo=float(saldo),
                    mostrar_origen=True,
                    mostrar_destino=False,
                )
                periodo_actual.movimientos.append(movimiento.to_dict())

        # --- Convertir a lista ordenada con totales en float ---
        return [
            {
                "anio": p.anio,
                "mes": p.mes,
                "movimientos": p.movimientos,
                "total_entradas": float(p.total_entradas),
                "total_salidas": float(p.total_salidas),
            }
            for p in [periodos_dict[k] for k in sorted(periodos_dict.keys())]
        ]

    @classmethod
    def _procesar_movimiento_traslado(
        cls,
        item,
        doc,
        tipo_doc,
        cantidad: Decimal,
        consecutivo: str,
        bodegas_ids: Optional[List[int]],
        periodos_dict: Dict[str, PeriodoKardexDTO],
        key: str,
        saldo: Decimal,
    ) -> Decimal:
        """
        Procesa un movimiento de traslado, generando registros de entrada y salida.

        Los traslados afectan dos bodegas:
        - Bodega origen: registra SALIDA (resta del saldo)
        - Bodega destino: registra ENTRADA (suma al saldo)

        Fórmulas aplicadas:
        - Saldo después de salida = Saldo actual - Cantidad trasladada
        - Saldo después de entrada = Saldo actual + Cantidad trasladada

        Solo se registran movimientos si la bodega está en el filtro.

        Args:
            item: Item del documento (DocumentoItem).
            doc: Documento asociado.
            tipo_doc: Tipo de documento.
            cantidad: Cantidad trasladada.
            consecutivo: Código y número del documento.
            bodegas_ids: IDs de bodegas filtradas.
            periodos_dict: Diccionario de periodos para agregar movimientos.
            key: Clave del periodo ("YYYY-MM").
            saldo: Saldo actual antes del traslado.

        Returns:
            Decimal: Nuevo saldo después de procesar el traslado.
        """
        bodega_origen_en_filtro = not bodegas_ids or (
            item.bodega_id and item.bodega_id in bodegas_ids
        )
        bodega_destino_en_filtro = not bodegas_ids or (
            item.bodega_destino_id and item.bodega_destino_id in bodegas_ids
        )
        periodo_actual = periodos_dict[key]

        # Salida desde bodega origen
        if bodega_origen_en_filtro and item.bodega:
            saldo -= cantidad
            periodo_actual.total_salidas += cantidad
            movimiento_salida = MovimientoDetalladoDTO(
                fecha=doc.fecha.strftime("%Y/%m/%d"),
                consecutivo=consecutivo,
                numero_documento=doc.documento_externo
                or str(doc.numero_documento or ""),
                descripcion=(
                    f"Traslado a {item.bodega_destino.descripcion}"
                    if item.bodega_destino
                    else (tipo_doc.descripcion if tipo_doc else "Traslado")
                ),
                bodega_origen=item.bodega.prefijo,
                bodega_destino="",
                entrada=None,
                salida=float(cantidad),
                saldo=float(saldo),
                mostrar_origen=True,
                mostrar_destino=False,
            )
            periodo_actual.movimientos.append(movimiento_salida.to_dict())

        # Entrada a bodega destino
        if bodega_destino_en_filtro and item.bodega_destino:
            saldo += cantidad
            periodo_actual.total_entradas += cantidad
            movimiento_entrada = MovimientoDetalladoDTO(
                fecha=doc.fecha.strftime("%Y/%m/%d"),
                consecutivo=consecutivo,
                numero_documento=doc.documento_externo
                or str(doc.numero_documento or ""),
                descripcion=(
                    f"Traslado desde {item.bodega.descripcion}"
                    if item.bodega
                    else (tipo_doc.descripcion if tipo_doc else "Traslado")
                ),
                bodega_origen="",
                bodega_destino=item.bodega_destino.prefijo,
                entrada=float(cantidad),
                salida=None,
                saldo=float(saldo),
                mostrar_origen=False,
                mostrar_destino=True,
            )
            periodo_actual.movimientos.append(movimiento_entrada.to_dict())

        return saldo

    # =========================================================================
    # MÉTODOS DE FILTROS: Construcción de contexto para templates
    # =========================================================================

    @classmethod
    def _kardex_filtros_context(
        cls,
        periodo_desde: Optional[Dict[str, int]],
        periodo_hasta: Optional[Dict[str, int]],
        bodegas_ids: Optional[List[int]],
        tipos_documento_ids: Optional[List[int]],
    ) -> Dict:
        """
        Construye el contexto de filtros para mostrar en el template PDF.

        Mejora: Muestra "Todas" cuando se seleccionan todas las bodegas disponibles.

        Returns:
            Diccionario con periodos formateados y nombres de bodegas/tipos.
        """

        def fmt_periodo(p):
            """Formatea periodo como 'YYYY/MM' o 'Inicio' si no existe."""
            return (
                f"{p['anio']}/{p['mes']:02d}"
                if p and p.get("anio") and p.get("mes")
                else "Inicio"
            )

        # Obtener nombres de bodegas
        # Si solo hay 1 bodega en el sistema, mostrar su nombre en vez de "Todas"
        bodegas_nombres = []
        if bodegas_ids:
            total_bodegas = Bodega.objects.filter(
                activo=True, maneja_existencias=True
            ).count()
            if len(bodegas_ids) >= total_bodegas and total_bodegas == 1:
                # Solo existe 1 bodega y se seleccionó → mostrar su nombre
                bodegas_nombres = list(
                    Bodega.objects.filter(id__in=bodegas_ids)
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )
            elif len(bodegas_ids) >= total_bodegas:
                # Se seleccionaron todas las bodegas (más de 1)
                bodegas_nombres = []  # Template mostrará "Todas"
            else:
                # Solo algunas bodegas seleccionadas
                bodegas_nombres = list(
                    Bodega.objects.filter(id__in=bodegas_ids)
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )

        # Obtener nombres de tipos de documento
        # Si solo hay 1 tipo en el sistema, mostrar su nombre en vez de "Todos"
        tipos_nombres = []
        if tipos_documento_ids:
            total_tipos_bd = TipoDocumento.objects.filter(
                activo=True, afecta_inventario=True
            ).count()
            tipos_validos = set(
                TipoDocumento.objects.filter(
                    id__in=tipos_documento_ids, activo=True, afecta_inventario=True
                ).values_list("id", flat=True)
            )
            if len(tipos_validos) >= total_tipos_bd and total_tipos_bd == 1:
                # Solo existe 1 tipo de documento y se seleccionó → mostrar su nombre
                tipos_nombres = list(
                    TipoDocumento.objects.filter(
                        id__in=tipos_documento_ids, activo=True, afecta_inventario=True
                    )
                    .exclude(naturaleza="T")
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )
            elif len(tipos_validos) < total_tipos_bd:
                # Solo algunos tipos seleccionados
                tipos_nombres = list(
                    TipoDocumento.objects.filter(
                        id__in=tipos_documento_ids, activo=True, afecta_inventario=True
                    )
                    .exclude(naturaleza="T")
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )

        return {
            "periodo_desde": fmt_periodo(periodo_desde),
            "periodo_hasta": (
                fmt_periodo(periodo_hasta)
                if periodo_hasta and periodo_hasta.get("anio")
                else "Actual"
            ),
            "bodegas_nombres": bodegas_nombres,
            "tipos_documento_nombres": tipos_nombres,
        }
