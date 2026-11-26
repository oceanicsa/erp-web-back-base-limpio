"""
Servicio para obtener métricas y estadísticas del dashboard.
"""
from django.utils.translation import gettext as _

# pylint: disable=broad-exception-caught,logging-fstring-interpolation
# pylint: disable=too-many-locals,redefined-argument-from-local,protected-access

import logging
from datetime import date, timedelta
from decimal import Decimal
from typing import Dict, List

from dateutil.relativedelta import relativedelta
from django.db.models import Case, Count, DecimalField, Q, QuerySet, Sum, When
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from ewoa.common.utils.meses_utils import nombre_mes_corto
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, DocumentoItem, EstadoPagoChoices
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.productos import Producto, ProductoPrecio
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.pos.services.proceso_diario_operacion_service import (
    ProcesoDiarioOperacionService,
)
from ewoa.pos.utils.fecha_operativa import filtro_kpi_ventas_hoy_documento

logger = logging.getLogger(__name__)

PRECIO_LISTA_INVENTARIO_KPI = 1
SIN_UNIDAD_DESCRIPCION = "Sin unidad de medida"


class DashboardService:
    """
    Servicio para obtener datos del dashboard financiero.
    """

    @staticmethod
    def _obtener_tipos_venta() -> "QuerySet[int]":
        """Obtiene los IDs de tipos de documento de factura de venta.

        Solo incluye clase_documento=1 (Factura Venta). Las notas crédito se restan
        aparte para obtener ventas netas.
        """
        return TipoDocumento.objects.filter(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA, activo=True
        ).values_list("id", flat=True)

    @staticmethod
    def _obtener_tipos_nc_venta() -> "QuerySet[int]":
        """
        IDs de tipos Nota Crédito de factura de venta (clase_documento=2).
        """
        return TipoDocumento.objects.filter(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            activo=True,
        ).values_list("id", flat=True)

    @staticmethod
    def _filtro_documentos_venta_cobradas(tipos_venta=None) -> Q:
        """
        Facturas de venta no anuladas y con pago registrado.
        """
        if tipos_venta is None:
            tipos_venta = DashboardService._obtener_tipos_venta()
        return Q(
            tipo_de_documento__in=tipos_venta,
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
        )

    @staticmethod
    def _filtro_documentos_nc_venta(tipos_nc=None) -> Q:
        """
        Notas crédito de venta no anuladas (se restan de las ventas netas).
        """
        if tipos_nc is None:
            tipos_nc = DashboardService._obtener_tipos_nc_venta()
        return Q(
            tipo_de_documento__in=tipos_nc,
            anulado=False,
        )

    @staticmethod
    def _filtro_bodega_item(bodega_id: int | None) -> Q:
        if bodega_id is None:
            return Q()
        return Q(bodega_id=bodega_id)

    @staticmethod
    def _filtro_documentos_venta_cobradas_item(tipos_venta=None) -> Q:
        if tipos_venta is None:
            tipos_venta = DashboardService._obtener_tipos_venta()
        return Q(
            documento__tipo_de_documento__in=tipos_venta,
            documento__anulado=False,
            documento__estado_pago=EstadoPagoChoices.PAGADO,
        )

    @staticmethod
    def _filtro_documentos_nc_venta_item(tipos_nc=None) -> Q:
        if tipos_nc is None:
            tipos_nc = DashboardService._obtener_tipos_nc_venta()
        return Q(
            documento__tipo_de_documento__in=tipos_nc,
            documento__anulado=False,
        )

    @staticmethod
    def _agregar_totales_ventas_por_periodo(
        filtro_base: Q, ahora, filtro_hoy: Q
    ) -> Dict:
        """
        Suma tot_gran_total por hoy / mes / año con Case/When en una query.
        """
        return Documento.objects.filter(filtro_base).aggregate(
            ventas_hoy=Coalesce(
                Sum("tot_gran_total", filter=filtro_hoy),
                Decimal("0.00"),
            ),
            ventas_mes=Coalesce(
                Sum(
                    Case(
                        When(
                            fecha__year=ahora.year,
                            fecha__month=ahora.month,
                            then="tot_gran_total",
                        ),
                        output_field=DecimalField(),
                    )
                ),
                Decimal("0.00"),
            ),
            ventas_anio=Coalesce(
                Sum(
                    Case(
                        When(fecha__year=ahora.year, then="tot_gran_total"),
                        output_field=DecimalField(),
                    )
                ),
                Decimal("0.00"),
            ),
        )

    @staticmethod
    def _agregar_totales_ventas_item_por_periodo(
        filtro_base: Q, ahora, bodega_id: int, filtro_hoy: Q
    ) -> Dict:
        """
        Suma tot_gran_total de ítems por hoy / mes / año (filtro por bodega).
        """
        return DocumentoItem.objects.filter(
            filtro_base,
            DashboardService._filtro_bodega_item(bodega_id),
        ).aggregate(
            ventas_hoy=Coalesce(
                Sum("tot_gran_total", filter=filtro_hoy),
                Decimal("0.00"),
            ),
            ventas_mes=Coalesce(
                Sum(
                    Case(
                        When(
                            documento__fecha__year=ahora.year,
                            documento__fecha__month=ahora.month,
                            then="tot_gran_total",
                        ),
                        output_field=DecimalField(),
                    )
                ),
                Decimal("0.00"),
            ),
            ventas_anio=Coalesce(
                Sum(
                    Case(
                        When(documento__fecha__year=ahora.year, then="tot_gran_total"),
                        output_field=DecimalField(),
                    )
                ),
                Decimal("0.00"),
            ),
        )

    @staticmethod
    def obtener_ventas_kpi(bodega_id: int | None = None) -> Dict:
        """
        Obtiene los KPIs de ventas netas (hoy, mes actual, año actual).

        Ventas netas = facturas de venta pagadas − notas crédito no anuladas.

        «Hoy»: calendario Colombia sin proceso diario o sin turno abierto; con
        proceso diario y caja abierta, ventas del día operativo del turno.

        Returns:
            Dict con hoy, mes, anio
        """
        try:
            ahora = timezone.now()
            tipos_venta = list(DashboardService._obtener_tipos_venta())
            tipos_nc = list(DashboardService._obtener_tipos_nc_venta())
            usa_pd = ProcesoDiarioOperacionService.usa_proceso_diario()
            filtro_hoy_doc = filtro_kpi_ventas_hoy_documento(
                usa_proceso_diario=usa_pd,
                bodega_id=bodega_id,
            )
            filtro_hoy_item = filtro_kpi_ventas_hoy_documento(
                usa_proceso_diario=usa_pd,
                bodega_id=bodega_id,
                field_prefix="documento__",
            )

            if bodega_id is None:
                ventas = DashboardService._agregar_totales_ventas_por_periodo(
                    DashboardService._filtro_documentos_venta_cobradas(tipos_venta),
                    ahora,
                    filtro_hoy_doc,
                )
                notas_credito = DashboardService._agregar_totales_ventas_por_periodo(
                    DashboardService._filtro_documentos_nc_venta(tipos_nc),
                    ahora,
                    filtro_hoy_doc,
                )
            else:
                ventas = DashboardService._agregar_totales_ventas_item_por_periodo(
                    DashboardService._filtro_documentos_venta_cobradas_item(
                        tipos_venta
                    ),
                    ahora,
                    bodega_id,
                    filtro_hoy_item,
                )
                notas_credito = (
                    DashboardService._agregar_totales_ventas_item_por_periodo(
                        DashboardService._filtro_documentos_nc_venta_item(tipos_nc),
                        ahora,
                        bodega_id,
                        filtro_hoy_item,
                    )
                )

            return {
                "hoy": float(ventas["ventas_hoy"] - notas_credito["ventas_hoy"]),
                "mes": float(ventas["ventas_mes"] - notas_credito["ventas_mes"]),
                "anio": float(ventas["ventas_anio"] - notas_credito["ventas_anio"]),
            }

        except Exception as e:
            logger.error(f"Error al obtener KPIs de ventas: {str(e)}")
            return {"hoy": 0.0, "mes": 0.0, "anio": 0.0}

    @staticmethod
    def _inventario_kpi_vacio(productos_activos: int = 0) -> Dict:
        return {
            "valor_total": 0.0,
            "costo_total": 0.0,
            "stock_total": 0.0,
            "venta_potencial": 0.0,
            "margen": 0.0,
            "productos_activos": productos_activos,
            "stock_por_unidad": DashboardService._construir_stock_por_unidad({}),
        }

    @staticmethod
    def _construir_stock_por_unidad(
        stock_por_unidad_id: Dict[int | None, Decimal],
    ) -> list:
        """
        Arma el desglose por unidad de medida del tenant (catálogo activo).

        ``stock_por_unidad_id``: mapa unidad_medida_id → cantidad (None = sin unidad).
        """
        agrupado = {
            key: Decimal(str(valor or 0))
            for key, valor in (stock_por_unidad_id or {}).items()
        }
        return DashboardService._filas_stock_por_unidad(agrupado)

    @staticmethod
    def _filas_stock_por_unidad(agrupado: dict) -> list:
        filas_catalogo = []
        for unidad in UnidadDeMedida.objects.filter(activo=True).values(
            "id", "codigo", "descripcion"
        ):
            cantidad = agrupado.get(unidad["id"], Decimal("0"))
            filas_catalogo.append(
                {
                    "unidad_medida_id": unidad["id"],
                    "codigo": unidad["codigo"] or "",
                    "descripcion": unidad["descripcion"] or unidad["codigo"] or "",
                    "cantidad": float(cantidad),
                }
            )
        filas_catalogo.sort(key=lambda fila: fila["cantidad"], reverse=True)
        sin_unidad = agrupado.get(None, Decimal("0"))
        filas_catalogo.append(
            {
                "unidad_medida_id": None,
                "codigo": "",
                "descripcion": SIN_UNIDAD_DESCRIPCION,
                "cantidad": float(sin_unidad),
            }
        )
        return filas_catalogo

    @staticmethod
    def _calcular_margen_inventario_kpi(
        costo_total: Decimal, venta_potencial: Decimal
    ) -> Decimal:
        if venta_potencial <= 0:
            return Decimal("0")
        return ((venta_potencial - costo_total) / venta_potencial) * Decimal("100")

    @staticmethod
    def obtener_inventario_kpi(bodega_id: int | None = None) -> Dict:
        """Obtiene los KPIs de inventario a la fecha actual (BD del tenant actual).

        Usa la misma lógica de saldo a fecha que el informe de Saldos Detallado /
        listado de productos (incluye movimientos intramensuales), no solo el
        cierre crudo de ``SaldoProducto`` del último mes con filas.

        - stock_total: suma de saldos **positivos** (unidades disponibles)
        - costo_total: suma de saldo × costo_ultimo (solo saldos positivos)
        - venta_potencial: suma de saldo × precio de lista #1
        - margen: ((venta_potencial - costo_total) / venta_potencial) × 100
        """
        from calendar import monthrange

        from ewoa.inventory.models.bodega import Bodega
        from ewoa.inventory.services.saldos_detallado_service import (
            SaldosDetalladoService,
        )

        try:
            productos_activos = Producto.objects.filter(activo=True).count()

            fecha_corte = timezone.localdate()
            es_ultimo_dia = (
                fecha_corte.day == monthrange(fecha_corte.year, fecha_corte.month)[1]
            )

            if bodega_id is not None:
                bodega_ids = list(
                    Bodega.objects.filter(
                        id=bodega_id, activo=True, maneja_existencias=True
                    ).values_list("id", flat=True)
                )
            else:
                bodega_ids = list(
                    Bodega.objects.filter(
                        activo=True, maneja_existencias=True
                    ).values_list("id", flat=True)
                )
            if not bodega_ids:
                return DashboardService._inventario_kpi_vacio(productos_activos)

            productos = list(
                Producto.objects.filter(activo=True, maneja_existencias=True).only(
                    "id", "costo_ultimo", "unidad_medida_id"
                )
            )
            if not productos:
                return DashboardService._inventario_kpi_vacio(productos_activos)

            producto_ids = [p.id for p in productos]
            precios_lista = {
                row["producto_id"]: row["precio"] or Decimal("0")
                for row in ProductoPrecio.objects.filter(
                    producto_id__in=producto_ids,
                    numero_precio=PRECIO_LISTA_INVENTARIO_KPI,
                    activo=True,
                ).values("producto_id", "precio")
            }

            stock_total = Decimal("0")
            costo_total = Decimal("0")
            venta_potencial = Decimal("0")
            stock_por_unidad_id: Dict[int | None, Decimal] = {}

            for producto in productos:
                costo_ultimo = Decimal(str(producto.costo_ultimo or 0))
                precio_venta = Decimal(str(precios_lista.get(producto.id, 0) or 0))
                unidad_id = getattr(producto, "unidad_medida_id", None)
                for bodega_id in bodega_ids:
                    saldo_data = SaldosDetalladoService._calcular_saldo_a_fecha(
                        producto.id,
                        bodega_id,
                        fecha_corte,
                        es_ultimo_dia,
                        "costo_ultimo",
                    )
                    saldo = Decimal(str(saldo_data.get("saldo") or 0))
                    if saldo <= 0:
                        continue
                    stock_total += saldo
                    costo_total += saldo * costo_ultimo
                    venta_potencial += saldo * precio_venta
                    stock_por_unidad_id[unidad_id] = (
                        stock_por_unidad_id.get(unidad_id, Decimal("0")) + saldo
                    )

            margen = DashboardService._calcular_margen_inventario_kpi(
                costo_total, venta_potencial
            )
            stock_por_unidad = DashboardService._construir_stock_por_unidad(
                stock_por_unidad_id
            )

            return {
                "valor_total": float(costo_total),
                "costo_total": float(costo_total),
                "stock_total": float(stock_total),
                "venta_potencial": float(venta_potencial),
                "margen": float(margen.quantize(Decimal("0.01"))),
                "productos_activos": productos_activos,
                "stock_por_unidad": stock_por_unidad,
            }

        except Exception as e:
            logger.error(f"Error al obtener KPIs de inventario: {str(e)}")
            return DashboardService._inventario_kpi_vacio(0)

    @staticmethod
    def _totales_por_clave(
        filtro: Q,
        fecha_desde: date,
        fecha_hasta: date,
        *,
        por_mes: bool = False,
        bodega_id: int | None = None,
    ) -> Dict:
        """
        Agrega tot_gran_total por fecha o por mes TruncMonth.
        """
        if bodega_id is None:
            qs = Documento.objects.filter(
                filtro,
                fecha__gte=fecha_desde,
                fecha__lte=fecha_hasta,
            )
            if por_mes:
                filas = (
                    qs.annotate(mes_fecha=TruncMonth("fecha"))
                    .values("mes_fecha")
                    .annotate(total=Coalesce(Sum("tot_gran_total"), Decimal("0.00")))
                )
                return {f["mes_fecha"]: f["total"] for f in filas}

            filas = qs.values("fecha").annotate(
                total=Coalesce(Sum("tot_gran_total"), Decimal("0.00"))
            )
            return {f["fecha"]: f["total"] for f in filas}

        qs = DocumentoItem.objects.filter(
            filtro,
            DashboardService._filtro_bodega_item(bodega_id),
            documento__fecha__gte=fecha_desde,
            documento__fecha__lte=fecha_hasta,
        )
        if por_mes:
            filas = (
                qs.annotate(mes_fecha=TruncMonth("documento__fecha"))
                .values("mes_fecha")
                .annotate(total=Coalesce(Sum("tot_gran_total"), Decimal("0.00")))
            )
            return {f["mes_fecha"]: f["total"] for f in filas}

        filas = qs.values("documento__fecha").annotate(
            total=Coalesce(Sum("tot_gran_total"), Decimal("0.00"))
        )
        return {f["documento__fecha"]: f["total"] for f in filas}

    @staticmethod
    def obtener_ventas_semana(bodega_id: int | None = None) -> List[Dict]:
        """Obtiene las ventas netas diarias de los últimos 7 días (FV pagadas − NC).

        Returns:
            Lista de 7 elementos con fecha y total de ventas por día,
            ordenados del más antiguo al más reciente.
        """
        try:
            ahora = timezone.now()
            hoy = ahora.date()
            hace_7_dias = hoy - timedelta(days=6)

            tipos_venta = list(DashboardService._obtener_tipos_venta())
            tipos_nc = list(DashboardService._obtener_tipos_nc_venta())

            filtro_ventas = (
                DashboardService._filtro_documentos_venta_cobradas(tipos_venta)
                if bodega_id is None
                else DashboardService._filtro_documentos_venta_cobradas_item(
                    tipos_venta
                )
            )
            filtro_nc = (
                DashboardService._filtro_documentos_nc_venta(tipos_nc)
                if bodega_id is None
                else DashboardService._filtro_documentos_nc_venta_item(tipos_nc)
            )
            ventas_dict = DashboardService._totales_por_clave(
                filtro_ventas,
                hace_7_dias,
                hoy,
                bodega_id=bodega_id,
            )
            nc_dict = DashboardService._totales_por_clave(
                filtro_nc,
                hace_7_dias,
                hoy,
                bodega_id=bodega_id,
            )

            resultado = []
            for i in range(7):
                fecha = hace_7_dias + timedelta(days=i)
                total_neto = ventas_dict.get(fecha, Decimal("0.00")) - nc_dict.get(
                    fecha, Decimal("0.00")
                )
                resultado.append(
                    {
                        "fecha": fecha.isoformat(),
                        "dia": fecha.strftime("%a"),  # Abreviatura del día
                        "total": float(total_neto),
                    }
                )

            return resultado

        except Exception as e:
            logger.error(f"Error al obtener ventas de la semana: {str(e)}")
            # Retornar 7 días con 0
            hoy = date.today()
            return [
                {
                    "fecha": (hoy - timedelta(days=6 - i)).isoformat(),
                    "dia": "",
                    "total": 0.0,
                }
                for i in range(7)
            ]

    @staticmethod
    def obtener_ventas_mensuales(
        meses: int = 12, bodega_id: int | None = None
    ) -> List[Dict]:
        """Obtiene las ventas netas mensuales de los últimos N meses (FV pagadas − NC).

        Args:
            meses: Número de meses a consultar (6, 12 o 24)

        Returns:
            List de Dict con mes, mes_numero, anio, total, fecha
        """
        try:
            ahora = timezone.now()
            hoy = ahora.date()

            # Calcular fecha fin (último día del mes actual) usando relativedelta
            fecha_fin = (hoy.replace(day=1) + relativedelta(months=1)) - timedelta(
                days=1
            )

            # Calcular fecha inicio con relativedelta
            fecha_inicio = hoy + relativedelta(months=-meses, day=1)

            filtro_ventas = (
                DashboardService._filtro_documentos_venta_cobradas()
                if bodega_id is None
                else DashboardService._filtro_documentos_venta_cobradas_item()
            )
            filtro_nc = (
                DashboardService._filtro_documentos_nc_venta()
                if bodega_id is None
                else DashboardService._filtro_documentos_nc_venta_item()
            )
            ventas_por_mes = DashboardService._totales_por_clave(
                filtro_ventas,
                fecha_inicio,
                fecha_fin,
                por_mes=True,
                bodega_id=bodega_id,
            )
            nc_por_mes = DashboardService._totales_por_clave(
                filtro_nc,
                fecha_inicio,
                fecha_fin,
                por_mes=True,
                bodega_id=bodega_id,
            )

            claves_mes = set(ventas_por_mes) | set(nc_por_mes)
            resultado = []
            for mes_fecha in sorted(claves_mes):
                total_neto = ventas_por_mes.get(
                    mes_fecha, Decimal("0.00")
                ) - nc_por_mes.get(mes_fecha, Decimal("0.00"))
                resultado.append(
                    {
                        "mes": nombre_mes_corto(mes_fecha.month),
                        "mes_numero": mes_fecha.month,
                        "anio": mes_fecha.year,
                        "total": float(total_neto),
                        "fecha": mes_fecha.strftime("%Y-%m-%d"),
                    }
                )

            # Ordenar y limitar
            resultado.sort(key=lambda x: (x["anio"], x["mes_numero"]))
            return resultado[-meses:]

        except Exception as e:
            logger.error(f"Error al obtener ventas mensuales: {str(e)}")
            return []

    @staticmethod
    def obtener_tendencia_ventas_general(
        mes: int = None, anio: int = None, bodega_id: int | None = None
    ) -> Dict:
        """Calcula la tendencia general de ventas comparando el total de unidades
        vendidas en un período específico vs el mes anterior completo.

        Args:
            mes: Mes a consultar (1-12). Si es None, usa el mes actual.
            anio: Año a consultar. Si es None, usa el año actual.

        Returns:
            Dict con total_actual, total_anterior, variacion_porcentual
        """
        try:
            ahora = timezone.now()
            hoy = ahora.date()

            # Si se especifica mes y año, usar esos valores
            if mes is not None and anio is not None:
                from calendar import monthrange

                fecha_inicio_actual = date(anio, mes, 1)
                ultimo_dia = monthrange(anio, mes)[1]
                # Si es el mes actual, solo hasta hoy
                if anio == hoy.year and mes == hoy.month:
                    fecha_fin_actual = hoy
                else:
                    fecha_fin_actual = date(anio, mes, ultimo_dia)
            else:
                fecha_inicio_actual = hoy.replace(day=1)
                fecha_fin_actual = hoy

            # Período anterior: mes anterior COMPLETO (usando relativedelta)
            fecha_inicio_anterior = fecha_inicio_actual + relativedelta(months=-1)
            fecha_fin_anterior = fecha_inicio_actual - timedelta(days=1)

            # Verificar si estamos en el primer mes disponible (enero 2024)
            primer_mes_disponible = (
                (anio == 2024 and mes == 1) if mes and anio else False
            )

            tipos_venta = DashboardService._obtener_tipos_venta()

            filtro_items = Q(
                documento__tipo_de_documento__in=tipos_venta,
                documento__anulado=False,
            )
            if bodega_id is not None:
                filtro_items &= DashboardService._filtro_bodega_item(bodega_id)

            # Total ventas mes actual
            total_actual = DocumentoItem.objects.filter(
                filtro_items,
                documento__fecha__gte=fecha_inicio_actual,
                documento__fecha__lte=fecha_fin_actual,
            ).aggregate(total=Coalesce(Sum("cantidad"), Decimal("0.00")))["total"]

            # Solo calcular mes anterior si NO es el primer mes disponible
            total_anterior = Decimal("0.00")
            if not primer_mes_disponible:
                total_anterior = DocumentoItem.objects.filter(
                    filtro_items,
                    documento__fecha__gte=fecha_inicio_anterior,
                    documento__fecha__lte=fecha_fin_anterior,
                ).aggregate(total=Coalesce(Sum("cantidad"), Decimal("0.00")))["total"]

            total_actual = float(total_actual)
            total_anterior = float(total_anterior)

            # Calcular variación
            if total_anterior > 0:
                variacion = round(
                    ((total_actual - total_anterior) / total_anterior) * 100, 1
                )
            else:
                variacion = 100.0 if total_actual > 0 else 0.0

            return {
                "total_actual": total_actual,
                "total_anterior": total_anterior,
                "variacion_porcentual": variacion,
            }

        except Exception as e:
            logger.error(f"Error al obtener tendencia general: {str(e)}")
            return {"total_actual": 0, "total_anterior": 0, "variacion_porcentual": 0}

    @staticmethod
    def obtener_productos_mas_vendidos(
        limite: int = 10,
        mes: int = None,
        anio: int = None,
        bodega_id: int | None = None,
    ) -> List[Dict]:
        """Obtiene los productos más vendidos en un período específico, comparando con
        el mes anterior COMPLETO.

        Args:
            limite: Número de productos a retornar (5, 10, 20)
            mes: Mes a consultar (1-12). Si es None, usa el mes actual.
            anio: Año a consultar. Si es None, usa el año actual.

        Returns:
            List de Dict con producto_id, producto_nombre, categoria,
            cantidad_vendida, cantidad_vendida_anterior, variacion_porcentual,
            valor_total
        """
        try:
            ahora = timezone.now()
            hoy = ahora.date()

            # Si se especifica mes y año, usar esos valores
            if mes is not None and anio is not None:
                from calendar import monthrange

                # Período específico: mes completo
                fecha_inicio_actual = date(anio, mes, 1)
                ultimo_dia = monthrange(anio, mes)[1]
                # Si es el mes actual, solo hasta hoy
                if anio == hoy.year and mes == hoy.month:
                    fecha_fin_actual = hoy
                else:
                    fecha_fin_actual = date(anio, mes, ultimo_dia)
            else:
                # Período actual: desde el día 1 del mes actual hasta hoy
                fecha_inicio_actual = hoy.replace(day=1)
                fecha_fin_actual = hoy

            # Período anterior: mes anterior COMPLETO (usando relativedelta)
            fecha_inicio_anterior = fecha_inicio_actual + relativedelta(months=-1)
            fecha_fin_anterior = fecha_inicio_actual - timedelta(days=1)

            # Verificar si estamos en el primer mes disponible (enero 2024)
            # En ese caso, no hay datos del mes anterior
            primer_mes_disponible = (
                (anio == 2024 and mes == 1) if mes and anio else False
            )

            tipos_venta = DashboardService._obtener_tipos_venta()

            filtro_items = Q(
                documento__tipo_de_documento__in=tipos_venta,
                documento__anulado=False,
            )
            if bodega_id is not None:
                filtro_items &= DashboardService._filtro_bodega_item(bodega_id)

            # Productos más vendidos del período actual
            productos_vendidos = (
                DocumentoItem.objects.filter(
                    filtro_items,
                    documento__fecha__gte=fecha_inicio_actual,
                    documento__fecha__lte=fecha_fin_actual,
                )
                .values(
                    "producto__id",
                    "producto__descripcion",
                    "producto__grupo__descripcion",
                )
                .annotate(
                    cantidad_vendida=Coalesce(Sum("cantidad"), Decimal("0.00")),
                    valor_total=Coalesce(Sum("tot_gran_total"), Decimal("0.00")),
                )
                .order_by("-cantidad_vendida")[:limite]
            )

            producto_ids = [item["producto__id"] for item in productos_vendidos]

            # Solo buscar ventas del mes anterior si NO es el primer mes disponible
            ventas_anteriores_dict = {}
            if not primer_mes_disponible and producto_ids:
                ventas_anteriores_dict = {
                    item["producto__id"]: float(item["cantidad_vendida_anterior"])
                    for item in DocumentoItem.objects.filter(
                        filtro_items,
                        documento__fecha__gte=fecha_inicio_anterior,
                        documento__fecha__lte=fecha_fin_anterior,
                        producto__id__in=producto_ids,
                    )
                    .values("producto__id")
                    .annotate(
                        cantidad_vendida_anterior=Coalesce(
                            Sum("cantidad"), Decimal("0.00")
                        )
                    )
                }

            # Formatear resultados
            resultado = []
            for item in productos_vendidos:
                producto_id = item["producto__id"]
                cantidad_actual = float(item["cantidad_vendida"])
                cantidad_anterior = ventas_anteriores_dict.get(producto_id, 0.0)

                variacion = (
                    (cantidad_actual - cantidad_anterior) / cantidad_anterior * 100
                    if cantidad_anterior > 0
                    else (100.0 if cantidad_actual > 0 else 0.0)
                )

                resultado.append(
                    {
                        "producto_id": producto_id,
                        "producto_nombre": item["producto__descripcion"],
                        "categoria": item["producto__grupo__descripcion"]
                        or "Sin categoría",
                        "cantidad_vendida": cantidad_actual,
                        "cantidad_vendida_anterior": cantidad_anterior,
                        "variacion_porcentual": round(variacion, 1),
                        "valor_total": float(item["valor_total"]),
                    }
                )

            return resultado

        except Exception as e:
            logger.error(f"Error al obtener productos más vendidos: {str(e)}")
            return []

    @staticmethod
    def obtener_categorias_inventario(
        limite: int = None, bodega_id: int | None = None
    ) -> List[Dict]:
        """
        Obtiene las categorías (grupos) ordenadas por ventas históricas totales.

        Args:
            limite: Máximo de categorías (None = sin límite, todas)

        Returns:
            List de Dict con nombre, valor (ventas totales), productos_count
        """
        try:
            tipos_venta = list(DashboardService._obtener_tipos_venta())

            filtro_items = Q(
                documento__tipo_de_documento__in=tipos_venta,
                documento__anulado=False,
                producto__grupo__isnull=False,
            )
            if bodega_id is not None:
                filtro_items &= DashboardService._filtro_bodega_item(bodega_id)

            # Obtener ventas totales por categoría (grupo) - histórico completo
            query = (
                DocumentoItem.objects.filter(filtro_items)
                .values("producto__grupo__id", "producto__grupo__descripcion")
                .annotate(valor=Coalesce(Sum("tot_gran_total"), Decimal("0.00")))
                .order_by("-valor")
            )

            # Aplicar límite solo si se especifica
            if limite is not None:
                categorias = query[:limite]
            else:
                categorias = query

            # Contar productos activos por grupo desde la tabla Producto
            productos_por_grupo = dict(
                Producto.objects.filter(activo=True, grupo__isnull=False)
                .values("grupo__id")
                .annotate(count=Count("id"))
                .values_list("grupo__id", "count")
            )

            resultado = []
            for cat in categorias:
                grupo_id = cat["producto__grupo__id"]
                resultado.append(
                    {
                        "nombre": cat["producto__grupo__descripcion"] or "Sin nombre",
                        "valor": float(cat["valor"]),
                        "productos_count": productos_por_grupo.get(grupo_id, 0),
                    }
                )

            return resultado

        except Exception as e:
            logger.error(f"Error al obtener categorías de inventario: {str(e)}")
            return []

    @staticmethod
    def obtener_bodegas_top_ventas(
        limite: int = 5, bodega_id: int | None = None
    ) -> Dict:
        """Obtiene las bodegas con más ventas (histórico completo).

        Args:
            limite: Número máximo de bodegas a retornar (default: 5)

        Returns:
            Dict con:
            - bodegas: List de Dict con id, nombre, prefijo, valor_ventas
            - total_bodegas: int (cantidad total de bodegas activas)
        """
        from ewoa.inventory.models.bodega import Bodega

        try:
            tipos_venta = list(DashboardService._obtener_tipos_venta())

            # Contar total de bodegas activas
            total_bodegas = Bodega.objects.filter(activo=True).count()

            filtro_items = Q(
                documento__tipo_de_documento__in=tipos_venta,
                documento__anulado=False,
                bodega__isnull=False,
                bodega__activo=True,
            )
            if bodega_id is not None:
                filtro_items &= DashboardService._filtro_bodega_item(bodega_id)

            # Obtener ventas por bodega (histórico completo, sin filtro de fecha)
            # La bodega está en DocumentoItem, no en Documento
            bodegas_ventas = (
                DocumentoItem.objects.filter(filtro_items)
                .values("bodega__id", "bodega__descripcion", "bodega__prefijo")
                .annotate(valor_ventas=Coalesce(Sum("tot_gran_total"), Decimal("0.00")))
                .order_by("-valor_ventas")[:limite]
            )

            resultado = [
                {
                    "id": item["bodega__id"],
                    "nombre": item["bodega__descripcion"],
                    "prefijo": item["bodega__prefijo"],
                    "valor_ventas": float(item["valor_ventas"]),
                }
                for item in bodegas_ventas
            ]

            return {"bodegas": resultado, "total_bodegas": total_bodegas}

        except Exception as e:
            logger.error(f"Error al obtener bodegas top ventas: {str(e)}")
            return {"bodegas": [], "total_bodegas": 0}

    @staticmethod
    def _clases_compras_balance_facturacion() -> tuple[int, ...]:
        return (
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        )

    @staticmethod
    def _obtener_tipos_por_clases(clases: tuple[int, ...] | list[int]):
        return TipoDocumento.objects.filter(
            clase_documento__in=clases, activo=True
        ).values_list("id", flat=True)

    @staticmethod
    def _filtro_fecha_documento(periodicidad: str, ahora) -> Q:
        if periodicidad == "anio":
            return Q(fecha__year=ahora.year)
        return Q(fecha__year=ahora.year, fecha__month=ahora.month)

    @staticmethod
    def _filtro_fecha_documento_item(periodicidad: str, ahora) -> Q:
        if periodicidad == "anio":
            return Q(documento__fecha__year=ahora.year)
        return Q(
            documento__fecha__year=ahora.year,
            documento__fecha__month=ahora.month,
        )

    @staticmethod
    def obtener_balance_facturacion(
        periodicidad: str = "mes",
        bodega_id: int | None = None,
    ) -> Dict:
        """Balance operativo de facturación (sin contabilidad).

        Ventas: FV no anuladas (sin filtro estado_pago).
        Devoluciones: NC venta no anuladas.
        Compras: ítems producto en FC y documento soporte.
        Gastos: líneas GastoDocumento en FC y documento soporte.
        """
        periodicidad_norm = (periodicidad or "mes").strip().lower()
        if periodicidad_norm not in ("mes", "anio"):
            raise ValueError(_("periodicidad inválida"))

        ahora = timezone.now()
        try:
            tipos_fv = list(DashboardService._obtener_tipos_venta())
            tipos_nc = list(DashboardService._obtener_tipos_nc_venta())
            tipos_compra = list(
                DashboardService._obtener_tipos_por_clases(
                    DashboardService._clases_compras_balance_facturacion()
                )
            )

            filtro_fecha_doc = DashboardService._filtro_fecha_documento(
                periodicidad_norm, ahora
            )
            filtro_fecha_item = DashboardService._filtro_fecha_documento_item(
                periodicidad_norm, ahora
            )

            if bodega_id is None:
                ventas = Documento.objects.filter(
                    Q(tipo_de_documento__in=tipos_fv, anulado=False) & filtro_fecha_doc
                ).aggregate(total=Coalesce(Sum("tot_gran_total"), Decimal("0.00")))[
                    "total"
                ]
                devoluciones = Documento.objects.filter(
                    Q(tipo_de_documento__in=tipos_nc, anulado=False) & filtro_fecha_doc
                ).aggregate(total=Coalesce(Sum("tot_gran_total"), Decimal("0.00")))[
                    "total"
                ]
            else:
                ventas = DocumentoItem.objects.filter(
                    Q(
                        documento__tipo_de_documento__in=tipos_fv,
                        documento__anulado=False,
                    )
                    & filtro_fecha_item,
                    DashboardService._filtro_bodega_item(bodega_id),
                ).aggregate(total=Coalesce(Sum("tot_gran_total"), Decimal("0.00")))[
                    "total"
                ]
                devoluciones = DocumentoItem.objects.filter(
                    Q(
                        documento__tipo_de_documento__in=tipos_nc,
                        documento__anulado=False,
                    )
                    & filtro_fecha_item,
                    DashboardService._filtro_bodega_item(bodega_id),
                ).aggregate(total=Coalesce(Sum("tot_gran_total"), Decimal("0.00")))[
                    "total"
                ]

            filtro_compras_item = (
                Q(
                    documento__tipo_de_documento__in=tipos_compra,
                    documento__anulado=False,
                )
                & filtro_fecha_item
            )
            compras_qs = DocumentoItem.objects.filter(filtro_compras_item)
            if bodega_id is not None:
                compras_qs = compras_qs.filter(
                    DashboardService._filtro_bodega_item(bodega_id)
                )
            compras = compras_qs.aggregate(
                total=Coalesce(Sum("tot_gran_total"), Decimal("0.00"))
            )["total"]

            filtro_gastos = (
                Q(
                    documento__tipo_de_documento__in=tipos_compra,
                    documento__anulado=False,
                )
                & filtro_fecha_item
            )
            gastos_qs = GastoDocumento.objects.filter(filtro_gastos)
            if bodega_id is not None:
                gastos_qs = gastos_qs.filter(
                    documento__documentos_items__bodega_id=bodega_id
                ).distinct()
            gastos = gastos_qs.aggregate(
                total=Coalesce(Sum("valor_total"), Decimal("0.00"))
            )["total"]

            ventas_dec = Decimal(str(ventas or 0))
            devoluciones_dec = Decimal(str(devoluciones or 0))
            compras_dec = Decimal(str(compras or 0))
            gastos_dec = Decimal(str(gastos or 0))
            balance = (ventas_dec - devoluciones_dec) - (compras_dec + gastos_dec)

            return {
                "periodicidad": periodicidad_norm,
                "mes": ahora.month,
                "anio": ahora.year,
                "ventas": float(ventas_dec),
                "devoluciones": float(devoluciones_dec),
                "compras": float(compras_dec),
                "gastos": float(gastos_dec),
                "balance": float(balance),
            }
        except ValueError:
            raise
        except Exception as e:
            logger.error(f"Error al obtener balance facturación: {str(e)}")
            ahora = timezone.now()
            return {
                "periodicidad": periodicidad_norm,
                "mes": ahora.month,
                "anio": ahora.year,
                "ventas": 0.0,
                "devoluciones": 0.0,
                "compras": 0.0,
                "gastos": 0.0,
                "balance": 0.0,
            }
