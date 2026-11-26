"""
Resumen de Ventas Service - Genera informes de ventas con múltiples agrupaciones.
Exportación a PDF y Excel.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional

from django.db.models import (
    Case,
    DecimalField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce, NullIf
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.inventory.models.documentos import Documento, DocumentoItem, DocumentoPago
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.date_utils import validar_rango_fechas
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)

# Constantes para clase de documento
CLASE_DOCUMENTO_NOTA_CREDITO = 2  # Nota Crédito de Factura de Venta

# Estado de edición confirmado
ESTADO_EDICION_CONFIRMADO = 1

AGRUPACIONES_VALIDAS = [
    "almacen_producto",
    "producto",
    "grupo",
    "subgrupo",
    "medios_publicitarios",
    "bodega_grupo",
    "vendedor_producto",
    "producto_fecha",
    "tarifa_iva_producto",
    "tipo_bodega_um",
    "tipo_documento",
    "cliente_producto",
    "informe_fiscal",
]

NOMBRES_AGRUPACION = {
    "almacen_producto": "Almacén / Producto",
    "producto": "Producto",
    "grupo": "Grupo de producto",
    "subgrupo": "Subgrupo de producto",
    "medios_publicitarios": "Medios publicitarios",
    "bodega_grupo": "Bodega / Grupo",
    "vendedor_producto": "Vendedor / Producto",
    "producto_fecha": "Producto / Fecha",
    "tarifa_iva_producto": "Tarifa IVA / Producto",
    "tipo_bodega_um": "Tipo / Bodega / U.M.",
    "tipo_documento": "Tipo Doc. / Documento",
    "cliente_producto": "Cliente / Producto",
    "informe_fiscal": "Informe fiscal",
}

AGRUPACIONES_DOS_NIVELES = {
    "almacen_producto",
    "bodega_grupo",
    "vendedor_producto",
    "producto_fecha",
    "tarifa_iva_producto",
    "tipo_bodega_um",
    "tipo_documento",
    "cliente_producto",
    "informe_fiscal",
}

# Nombres de columnas para agrupaciones de dos niveles en el template
NOMBRES_COLUMNA_AGRUPACION1 = {
    "almacen_producto": "Bodega",
    "bodega_grupo": "Bodega",
    "vendedor_producto": "Vendedor",
    "producto_fecha": "Producto",
    "tarifa_iva_producto": "Tarifa IVA",
    "tipo_bodega_um": "Tipo Inventario",
    "tipo_documento": "Tipo Documento",
    "cliente_producto": "Cliente",
    "informe_fiscal": "Tarifa IVA",
}

NOMBRES_COLUMNA_AGRUPACION2 = {
    "almacen_producto": "Producto",
    "bodega_grupo": "Grupo",
    "vendedor_producto": "Producto",
    "producto_fecha": "Fecha",
    "tarifa_iva_producto": "Producto",
    "tipo_bodega_um": "Bodega / U.M.",
    "tipo_documento": "Documento",
    "cliente_producto": "Producto",
    "informe_fiscal": "Producto",
}


@dataclass
class ResumenVentasParamsDTO:
    """
    Parámetros de entrada para el informe de Resumen de Ventas.
    """

    fecha_desde: str
    fecha_hasta: str
    agrupado_por: str
    documento_ids: List[int]
    tercero_id: Optional[int] = None
    producto_id: Optional[int] = None
    proveedor_id: Optional[int] = None
    referencia: Optional[str] = None
    vendedor_ids: Optional[List[int]] = None
    forma_pago_ids: Optional[List[int]] = None
    grupo_ids: Optional[List[int]] = None
    subgrupo_ids: Optional[List[int]] = None
    bodega_ids: Optional[List[int]] = None
    restar_notas_credito: bool = False
    incluir_impuestos: bool = True
    option_key: str = ""


@dataclass
class VentaAgrupacionDTO:
    """
    Representa una fila de venta agrupada.
    """

    agrupacion1: str
    agrupacion1_desc: str
    agrupacion2: Optional[str] = None
    agrupacion2_desc: Optional[str] = None
    cantidad: Decimal = field(default_factory=lambda: Decimal("0"))
    precio_total: Decimal = field(default_factory=lambda: Decimal("0"))
    subtotal_precio: Decimal = field(default_factory=lambda: Decimal("0"))
    iva: Decimal = field(default_factory=lambda: Decimal("0"))
    inc: Decimal = field(default_factory=lambda: Decimal("0"))
    descuento: Decimal = field(default_factory=lambda: Decimal("0"))
    total: Decimal = field(default_factory=lambda: Decimal("0"))
    documento_fecha: Optional[date] = None
    # Clave interna para match de NC — incluye todos los campos de agrupación reales
    _clave_match: Optional[str] = field(default=None, repr=False)

    def to_dict(self) -> Dict:
        """
        Convierte a diccionario con valores float para serialización.
        """
        return self._prepare_dict(formatear=False)

    def to_dict_formateado(self) -> Dict:
        """
        Convierte a diccionario con valores formateados para templates.
        """
        return self._prepare_dict(formatear=True)

    def _fecha_documento_str(self, formatear: bool) -> Optional[str]:
        if self.documento_fecha is None:
            return None
        if formatear:
            return self.documento_fecha.strftime("%Y/%m/%d")
        return self.documento_fecha.isoformat()

    def _prepare_dict(self, formatear: bool) -> Dict:
        """
        Prepara el diccionario con valores opcionalmente formateados.
        """
        row = {
            "agrupacion1_desc": self.agrupacion1_desc,
            "agrupacion2_desc": self.agrupacion2_desc,
            "cantidad": (
                formato_colombiano(self.cantidad, decimales=2)
                if formatear
                else float(self.cantidad)
            ),
            "precio_total": (
                formato_colombiano(self.precio_total, decimales=2)
                if formatear
                else float(self.precio_total)
            ),
            "iva": (
                formato_colombiano(self.iva, decimales=2)
                if formatear
                else float(self.iva)
            ),
            "inc": (
                formato_colombiano(self.inc, decimales=2)
                if formatear
                else float(self.inc)
            ),
            "descuento": (
                formato_colombiano(self.descuento, decimales=2)
                if formatear
                else float(self.descuento)
            ),
            "total": (
                formato_colombiano(self.total, decimales=2)
                if formatear
                else float(self.total)
            ),
        }
        fecha_doc = self._fecha_documento_str(formatear)
        if fecha_doc is not None:
            row["fecha_documento"] = fecha_doc
        return row

    def restar(self, otra: "VentaAgrupacionDTO") -> None:
        """
        Resta los valores de otra venta (para notas crédito).
        """
        self.cantidad -= otra.cantidad
        self.subtotal_precio -= otra.subtotal_precio
        self.iva -= otra.iva
        self.inc -= otra.inc
        self.descuento -= otra.descuento
        self.total -= otra.total
        if self.cantidad > 0:
            self.precio_total = (self.subtotal_precio / self.cantidad).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        else:
            self.precio_total = Decimal("0")


@dataclass
class TotalesVentasDTO:
    """
    Totales generales del informe.
    """

    total_cantidad: Decimal = field(default_factory=lambda: Decimal("0"))
    total_precio: Decimal = field(default_factory=lambda: Decimal("0"))
    total_iva: Decimal = field(default_factory=lambda: Decimal("0"))
    total_inc: Decimal = field(default_factory=lambda: Decimal("0"))
    total_descuento: Decimal = field(default_factory=lambda: Decimal("0"))
    total_general: Decimal = field(default_factory=lambda: Decimal("0"))
    total_registros: int = 0

    def to_dict(self) -> Dict:
        """
        Convierte a diccionario con valores float para serialización.
        """
        return self._prepare_dict(formatear=False)

    def to_dict_formateado(self) -> Dict:
        """
        Convierte a diccionario con valores formateados para templates.
        """
        return self._prepare_dict(formatear=True)

    def _prepare_dict(self, formatear: bool) -> Dict:
        """
        Prepara el diccionario con valores opcionalmente formateados.
        """
        base = {
            "total_cantidad": (
                formato_colombiano(self.total_cantidad, decimales=2)
                if formatear
                else float(self.total_cantidad)
            ),
            "total_precio": (
                formato_colombiano(self.total_precio, decimales=2)
                if formatear
                else float(self.total_precio)
            ),
            "total_iva": (
                formato_colombiano(self.total_iva, decimales=2)
                if formatear
                else float(self.total_iva)
            ),
            "total_inc": (
                formato_colombiano(self.total_inc, decimales=2)
                if formatear
                else float(self.total_inc)
            ),
            "total_descuento": (
                formato_colombiano(self.total_descuento, decimales=2)
                if formatear
                else float(self.total_descuento)
            ),
            "total_general": (
                formato_colombiano(self.total_general, decimales=2)
                if formatear
                else float(self.total_general)
            ),
            "total_registros": self.total_registros,
        }

        # Agregar versiones con símbolo $ solo para formato
        if formatear:
            base.update(
                {
                    "total_precio_fmt": f"$ {formato_colombiano(self.total_precio, decimales=2)}",
                    "total_iva_fmt": f"$ {formato_colombiano(self.total_iva, decimales=2)}",
                    "total_descuento_fmt": f"$ {formato_colombiano(self.total_descuento, decimales=2)}",
                    "total_general_fmt": f"$ {formato_colombiano(self.total_general, decimales=2)}",
                }
            )

        return base

    @classmethod
    def from_ventas(cls, ventas: List[VentaAgrupacionDTO]) -> "TotalesVentasDTO":
        """
        Calcula totales desde una lista de ventas.
        """
        if not ventas:
            return cls()

        return cls(
            total_cantidad=sum(v.cantidad for v in ventas),
            total_precio=sum(v.subtotal_precio for v in ventas),
            total_iva=sum(v.iva for v in ventas),
            total_inc=sum(v.inc for v in ventas),
            total_descuento=sum(v.descuento for v in ventas),
            total_general=sum(v.total for v in ventas),
            total_registros=len(ventas),
        )


@dataclass
class DatosReporteResumenVentasDTO:
    """DTO que encapsula todos los datos calculados para el reporte de Resumen de
    Ventas.

    Centraliza la lógica de cálculo para que PDF, Excel y API JSON compartan exactamente
    la misma fuente de datos, eliminando duplicación.
    """

    fecha_desde: date
    fecha_hasta: date
    agrupado_por: str
    nombre_agrupacion: str
    tiene_dos_niveles: bool
    ventas_dto: List[VentaAgrupacionDTO]
    totales: TotalesVentasDTO
    top_10: Dict[str, Any]
    formas_pago_totales: Dict[str, Any]
    restar_notas_credito: bool
    incluir_impuestos: bool


class ResumenVentasService:
    """
    Servicio para generar el informe de Resumen de Ventas.
    """

    @classmethod
    def calcular_datos_reporte(
        cls, params: ResumenVentasParamsDTO
    ) -> DatosReporteResumenVentasDTO:
        """Centraliza toda la lógica de cálculo del reporte de Resumen de Ventas.

        Ejecuta: validación → query → conversión a DTO → resta de NC → totales → top 10.
        Tanto PDF, Excel como API JSON deben usar este método como única fuente
        de datos calculados, garantizando consistencia.

        Args:
            params: DTO con todos los parámetros de filtrado y configuración.

        Returns:
            DatosReporteResumenVentasDTO con todos los datos listos para renderizar.

        Raises:
            ValueError: Si los parámetros son inválidos.
        """
        fecha_desde, fecha_hasta = validar_rango_fechas(
            params.fecha_desde, params.fecha_hasta
        )
        cls._validar_parametros(params)

        logger.info(
            f"Calculando datos Resumen de Ventas desde {fecha_desde} hasta {fecha_hasta}, "
            f"agrupación: {params.agrupado_por}, documentos: {params.documento_ids}"
        )

        ventas_raw = cls._ejecutar_query_ventas(fecha_desde, fecha_hasta, params)
        ventas_dto = cls._procesar_datos_ventas(ventas_raw, params.agrupado_por)

        if params.restar_notas_credito:
            cls._restar_notas_credito(ventas_dto, fecha_desde, fecha_hasta, params)

        totales = TotalesVentasDTO.from_ventas(ventas_dto)
        top_10 = cls._calcular_top_10(ventas_dto, totales)
        formas_pago_totales = cls._calcular_totales_formas_pago(
            fecha_desde, fecha_hasta, params, totales
        )

        nombre_agrupacion = NOMBRES_AGRUPACION.get(
            params.agrupado_por, params.agrupado_por
        )
        tiene_dos_niveles = params.agrupado_por in AGRUPACIONES_DOS_NIVELES

        logger.info(
            f"Resumen de Ventas calculado: {totales.total_registros} registros, total: {totales.total_general}"
        )

        return DatosReporteResumenVentasDTO(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            agrupado_por=params.agrupado_por,
            nombre_agrupacion=nombre_agrupacion,
            tiene_dos_niveles=tiene_dos_niveles,
            ventas_dto=ventas_dto,
            totales=totales,
            top_10=top_10,
            formas_pago_totales=formas_pago_totales,
            restar_notas_credito=params.restar_notas_credito,
            incluir_impuestos=params.incluir_impuestos,
        )

    @classmethod
    def obtener_datos_informe(
        cls, request, params: ResumenVentasParamsDTO
    ) -> Dict[str, Any]:
        """
        Obtiene los datos del informe de Resumen de Ventas (API JSON).
        """
        datos = cls.calcular_datos_reporte(params)

        return {
            "agrupado_por": datos.agrupado_por,
            "ventas": [v.to_dict() for v in datos.ventas_dto],
            "totales": datos.totales.to_dict(),
            "parametros": {
                "fecha_desde": str(datos.fecha_desde),
                "fecha_hasta": str(datos.fecha_hasta),
                "agrupado_por": datos.agrupado_por,
                "agrupacion_nombre": datos.nombre_agrupacion,
                "restar_notas_credito": datos.restar_notas_credito,
                "incluir_impuestos": datos.incluir_impuestos,
            },
        }

    @classmethod
    def exportar_pdf(cls, request, params: ResumenVentasParamsDTO) -> FileResponse:
        """Exporta el informe de Resumen de Ventas a PDF.

        Delega toda la lógica de cálculo a calcular_datos_reporte() y se limita a
        formatear, renderizar el template HTML y generar el PDF.
        """
        datos = cls.calcular_datos_reporte(params)

        logo_ctx = DocumentoImpresionService.get_logo_context(request)
        datos_empresa = DocumentoImpresionService.get_datos_empresa(request)

        ventas_formateadas = [v.to_dict_formateado() for v in datos.ventas_dto]
        totales_formateados = datos.totales.to_dict_formateado()

        context = {
            "titulo": "Informe Resumen de Ventas",
            "empresa": datos_empresa,
            **logo_ctx,
            "fecha_generacion": datetime.now(),
            "fecha_desde": datos.fecha_desde,
            "fecha_hasta": datos.fecha_hasta,
            "agrupacion": datos.nombre_agrupacion,
            "restar_notas_credito": "Sí" if datos.restar_notas_credito else "No",
            "incluir_impuestos": "Sí" if datos.incluir_impuestos else "No",
            "ventas": ventas_formateadas,
            "totales": totales_formateados,
            "tiene_segunda_agrupacion": datos.tiene_dos_niveles,
            "top_10": datos.top_10,
            "formas_pago_totales": datos.formas_pago_totales,
            "nombre_columna1": NOMBRES_COLUMNA_AGRUPACION1.get(
                datos.agrupado_por, "Agrupación 1"
            ),
            "nombre_columna2": NOMBRES_COLUMNA_AGRUPACION2.get(
                datos.agrupado_por, "Agrupación 2"
            ),
            "mostrar_fecha_documento": datos.agrupado_por == "tipo_documento",
        }

        html_content = render_to_string("pdf_templates/resumen_ventas.html", context)
        pdf_bytes = HTML(string=html_content).write_pdf()
        nombre_archivo = (
            f"resumen_ventas_{datos.fecha_desde:%Y%m%d}_{datos.fecha_hasta:%Y%m%d}.pdf"
        )

        logger.info(f"PDF Resumen de Ventas generado: {nombre_archivo}")

        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{nombre_archivo}"'
        response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response["Pragma"] = "no-cache"
        return response

    @staticmethod
    def _validar_parametros(params: ResumenVentasParamsDTO) -> None:
        if params.agrupado_por not in AGRUPACIONES_VALIDAS:
            raise ValueError(
                f"agrupado_por debe ser una de: {', '.join(AGRUPACIONES_VALIDAS)}"
            )
        if not params.documento_ids:
            raise ValueError(_("Debe seleccionar al menos un documento de salida"))

    @staticmethod
    def _qs_pagos_documento_venta():
        """
        Pagos de venta (excluye domicilio) usados para filtrar / prorratear.
        """
        return DocumentoPago.objects.filter(es_domicilio=False)

    @classmethod
    def _filtro_formas_pago(cls, forma_pago_ids: List[int]) -> Q:
        """Incluye documentos con la forma en ``DocumentoPago`` o, si no hay pagos, en
        la cabecera ``forma_de_pago``.

        Con pago múltiple la forma real está en ``DocumentoPago``; si hay filas de pago,
        la cabecera no decide inclusión (evita contar 100% por cabecera cuando el pago
        efectivo fue parcial / otra forma).
        """
        pagos_en_formas = cls._qs_pagos_documento_venta().filter(
            documento_id=OuterRef("documento_id"),
            forma_pago_id__in=forma_pago_ids,
        )
        tiene_pagos = cls._qs_pagos_documento_venta().filter(
            documento_id=OuterRef("documento_id"),
        )
        return Q(Exists(pagos_en_formas)) | (
            Q(documento__forma_de_pago_id__in=forma_pago_ids) & ~Q(Exists(tiene_pagos))
        )

    @classmethod
    def _anotar_factor_forma_pago(cls, queryset, forma_pago_ids: List[int]):
        """Factor 0..1 para prorratear ítems según el monto de las formas filtradas.

        - Con ``DocumentoPago``: sum(valor_pago de formas) / tot_gran_total doc.
        - Sin pagos y cabecera coincide: 1.
        """
        monto_formas = (
            cls._qs_pagos_documento_venta()
            .filter(
                documento_id=OuterRef("documento_id"),
                forma_pago_id__in=forma_pago_ids,
            )
            .values("documento_id")
            .annotate(total=Sum("valor_pago"))
            .values("total")[:1]
        )
        tiene_pagos = Exists(
            cls._qs_pagos_documento_venta().filter(
                documento_id=OuterRef("documento_id"),
            )
        )
        decimal_field = DecimalField(max_digits=24, decimal_places=10)
        monto = Coalesce(
            Subquery(monto_formas, output_field=decimal_field),
            Value(Decimal("0"), output_field=decimal_field),
        )
        ratio_pagos = ExpressionWrapper(
            monto
            / NullIf(
                F("documento__tot_gran_total"),
                Value(Decimal("0"), output_field=decimal_field),
            ),
            output_field=decimal_field,
        )
        return queryset.annotate(
            factor_forma_pago=Case(
                When(tiene_pagos, then=Coalesce(ratio_pagos, Value(Decimal("0")))),
                When(
                    documento__forma_de_pago_id__in=forma_pago_ids,
                    then=Value(Decimal("1"), output_field=decimal_field),
                ),
                default=Value(Decimal("0"), output_field=decimal_field),
                output_field=decimal_field,
            )
        )

    @staticmethod
    def _sum_campo_con_factor(campo: str, usar_factor: bool):
        """
        Suma un campo; si hay filtro de forma de pago, aplica factor de prorrateo.
        """
        decimal_out = DecimalField(max_digits=24, decimal_places=6)
        if not usar_factor:
            return Coalesce(Sum(campo), Value(Decimal("0"), output_field=decimal_out))
        return Coalesce(
            Sum(
                ExpressionWrapper(
                    F(campo) * F("factor_forma_pago"),
                    output_field=decimal_out,
                )
            ),
            Value(Decimal("0"), output_field=decimal_out),
        )

    @classmethod
    def _ejecutar_query_ventas(
        cls, fecha_desde: date, fecha_hasta: date, params: ResumenVentasParamsDTO
    ) -> List[Dict]:
        """
        Ejecuta la query principal para obtener datos de ventas agrupados.
        """
        filtro = cls._filtro_items_ventas(fecha_desde, fecha_hasta, params)

        qs = DocumentoItem.objects.filter(filtro)
        if params.forma_pago_ids:
            qs = cls._anotar_factor_forma_pago(qs, params.forma_pago_ids)

        return cls._aplicar_agrupacion(
            qs,
            params.agrupado_por,
            incluir_impuestos=params.incluir_impuestos,
            prorratear_forma_pago=bool(params.forma_pago_ids),
        )

    @classmethod
    def _aplicar_agrupacion(
        cls,
        queryset,
        agrupado_por: str,
        incluir_impuestos: bool = True,
        prorratear_forma_pago: bool = False,
    ) -> List[Dict]:
        """
        Aplica la agrupación específica al queryset.
        """
        # Si incluir_impuestos es True, el total es tot_gran_total (con IVA+INC).
        # Si es False, el total es tot_valor_total (base, sin IVA ni INC).
        campo_total = "tot_gran_total" if incluir_impuestos else "tot_valor_total"
        factor = prorratear_forma_pago

        agregaciones = {
            "cantidad": cls._sum_campo_con_factor("cantidad", factor),
            "subtotal_precio": cls._sum_campo_con_factor("precio_total", factor),
            "iva": cls._sum_campo_con_factor("tot_valor_iva", factor),
            "inc": cls._sum_campo_con_factor("tot_valor_inc", factor),
            "descuento": cls._sum_campo_con_factor("tot_descuento", factor),
            "total": cls._sum_campo_con_factor(campo_total, factor),
        }

        agrupaciones_config = {
            "producto": {
                "values": ["producto_id", "producto__codigo", "producto__descripcion"],
                "order": ["producto__descripcion"],
            },
            "almacen_producto": {
                "values": [
                    "bodega_id",
                    "bodega__descripcion",
                    "producto_id",
                    "producto__codigo",
                    "producto__descripcion",
                ],
                "order": ["bodega__descripcion", "producto__descripcion"],
            },
            "grupo": {
                "values": ["producto__grupo_id", "producto__grupo__descripcion"],
                "order": ["producto__grupo__descripcion"],
            },
            "subgrupo": {
                "values": [
                    "producto__subgrupo_id",
                    "producto__subgrupo__descripcion",
                ],
                "order": ["producto__subgrupo__descripcion"],
            },
            "bodega_grupo": {
                "values": [
                    "bodega_id",
                    "bodega__descripcion",
                    "producto__grupo_id",
                    "producto__grupo__descripcion",
                ],
                "order": ["bodega__descripcion", "producto__grupo__descripcion"],
            },
            "vendedor_producto": {
                "values": [
                    "documento__vendedor_id",
                    "documento__vendedor__nombre",
                    "producto_id",
                    "producto__descripcion",
                ],
                "order": ["documento__vendedor__nombre", "producto__descripcion"],
            },
            "producto_fecha": {
                "values": ["producto_id", "producto__descripcion", "documento__fecha"],
                "order": ["producto__descripcion", "documento__fecha"],
            },
            "tarifa_iva_producto": {
                "values": [
                    "impuesto_iva_id",
                    "impuesto_iva__descripcion",
                    "producto_id",
                    "producto__descripcion",
                ],
                "order": ["impuesto_iva__descripcion", "producto__descripcion"],
            },
            "tipo_bodega_um": {
                "values": [
                    "producto__tipo_inventario_id",
                    "producto__tipo_inventario__descripcion",
                    "bodega_id",
                    "bodega__descripcion",
                    "producto__unidad_medida_id",
                    "producto__unidad_medida__descripcion",
                ],
                "order": [
                    "producto__tipo_inventario__descripcion",
                    "bodega__descripcion",
                    "producto__unidad_medida__descripcion",
                ],
            },
            "tipo_documento": {
                "values": [
                    "documento__tipo_de_documento_id",
                    "documento__tipo_de_documento__descripcion",
                    "documento_id",
                    "documento__prefijo",
                    "documento__numero_documento",
                    "documento__fecha",
                ],
                "order": [
                    "documento__tipo_de_documento__descripcion",
                    "documento__numero_documento",
                    "documento_id",
                ],
            },
            "cliente_producto": {
                "values": [
                    "documento__tercero_id",
                    "documento__tercero__descripcion",
                    "producto_id",
                    "producto__descripcion",
                ],
                "order": ["documento__tercero__descripcion", "producto__descripcion"],
            },
            "informe_fiscal": {
                "values": [
                    "impuesto_iva_id",
                    "impuesto_iva__descripcion",
                    "impuesto_iva__porcentaje",
                    "producto_id",
                    "producto__codigo",
                    "producto__descripcion",
                ],
                "order": ["impuesto_iva__descripcion", "producto__descripcion"],
            },
            "medios_publicitarios": {
                "values": [
                    "documento__tercero__medio_publicitario_id",
                    "documento__tercero__medio_publicitario__descripcion",
                ],
                "order": ["documento__tercero__medio_publicitario__descripcion"],
            },
        }

        config = agrupaciones_config.get(agrupado_por)
        if not config:
            return []

        return list(
            queryset.values(*config["values"])
            .annotate(**agregaciones)
            .order_by(*config["order"])
        )

    @classmethod
    def _procesar_datos_ventas(
        cls, datos_raw: List[Dict], agrupado_por: str
    ) -> List[VentaAgrupacionDTO]:
        """
        Procesa los datos raw de la query a DTOs.
        """
        ventas: List[VentaAgrupacionDTO] = []
        for item in datos_raw:
            cantidad = item.get("cantidad", Decimal("0")) or Decimal("0")
            subtotal_precio = item.get("subtotal_precio", Decimal("0")) or Decimal("0")
            if cantidad > 0:
                precio_unitario = (subtotal_precio / cantidad).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            else:
                precio_unitario = Decimal("0")

            doc_fecha = (
                item.get("documento__fecha")
                if agrupado_por == "tipo_documento"
                else None
            )
            ventas.append(
                VentaAgrupacionDTO(
                    agrupacion1=cls._obtener_agrupacion1(item, agrupado_por),
                    agrupacion1_desc=cls._obtener_agrupacion1_desc(item, agrupado_por),
                    agrupacion2=cls._obtener_agrupacion2(item, agrupado_por),
                    agrupacion2_desc=cls._obtener_agrupacion2_desc(item, agrupado_por),
                    documento_fecha=doc_fecha,
                    cantidad=cantidad,
                    precio_total=precio_unitario,
                    subtotal_precio=subtotal_precio,
                    iva=item.get("iva", Decimal("0")),
                    inc=item.get("inc", Decimal("0")),
                    descuento=item.get("descuento", Decimal("0")),
                    total=item.get("total", Decimal("0")),
                    _clave_match=cls._generar_clave_match(item, agrupado_por),
                )
            )
        return ventas

    @staticmethod
    def _etiqueta_documento_informe(item: Dict) -> str:
        numero = item.get("documento__numero_documento")
        if numero is not None:
            return str(numero)
        doc_id = item.get("documento_id")
        return str(doc_id) if doc_id is not None else "-"

    @staticmethod
    def _generar_clave_match(item: Dict, agrupado_por: str) -> Optional[str]:
        """Genera una clave interna única para match de notas crédito.

        Utiliza TODOS los campos reales de agrupación de la query (no solo
        agrupacion1/agrupacion2 de display) para evitar colisiones de clave
        en agrupaciones compuestas como tipo_bodega_um.

        Returns:
            Clave string compuesta, o None si la agrupación no soporta resta de NC.
        """
        # tipo_documento agrupa por (tipo_doc_id, documento_id):
        # NC y FV tienen tipo_doc_id y documento_id diferentes, nunca matchean.
        # No tiene sentido semántico restar a nivel de documento individual.
        if agrupado_por == "tipo_documento":
            return None

        campos_por_agrupacion = {
            "producto": ["producto_id"],
            "almacen_producto": ["bodega_id", "producto_id"],
            "grupo": ["producto__grupo_id"],
            "subgrupo": ["producto__subgrupo_id"],
            "bodega_grupo": ["bodega_id", "producto__grupo_id"],
            "vendedor_producto": ["documento__vendedor_id", "producto_id"],
            "producto_fecha": ["producto_id", "documento__fecha"],
            "tarifa_iva_producto": ["impuesto_iva_id", "producto_id"],
            "tipo_bodega_um": [
                "producto__tipo_inventario_id",
                "bodega_id",
                "producto__unidad_medida_id",
            ],
            "cliente_producto": ["documento__tercero_id", "producto_id"],
            "informe_fiscal": ["impuesto_iva_id", "producto_id"],
            "medios_publicitarios": ["documento__tercero__medio_publicitario_id"],
        }

        campos = campos_por_agrupacion.get(agrupado_por)
        if not campos:
            return None

        return "|".join(str(item.get(c, "")) for c in campos)

    @staticmethod
    def _obtener_agrupacion1(item: Dict, agrupado_por: str) -> str:
        mapping = {
            "producto": "producto_id",
            "almacen_producto": "bodega_id",
            "grupo": "producto__grupo_id",
            "subgrupo": "producto__subgrupo_id",
            "bodega_grupo": "bodega_id",
            "vendedor_producto": "documento__vendedor_id",
            "producto_fecha": "producto_id",
            "tarifa_iva_producto": "impuesto_iva_id",
            "tipo_bodega_um": "producto__tipo_inventario_id",
            "tipo_documento": "documento__tipo_de_documento_id",
            "cliente_producto": "documento__tercero_id",
            "informe_fiscal": "impuesto_iva_id",
            "medios_publicitarios": "documento__tercero__medio_publicitario_id",
        }
        return str(item.get(mapping.get(agrupado_por, ""), ""))

    @staticmethod
    def _obtener_agrupacion1_desc(item: Dict, agrupado_por: str) -> str:
        if agrupado_por in ("producto", "producto_fecha"):
            codigo = item.get("producto__codigo", "")
            desc = item.get("producto__descripcion", "Sin producto")
            return f"{codigo} - {desc}" if codigo else desc

        mapping = {
            "almacen_producto": ("bodega__descripcion", "Sin bodega"),
            "grupo": ("producto__grupo__descripcion", "Sin grupo"),
            "subgrupo": ("producto__subgrupo__descripcion", "Sin subgrupo"),
            "bodega_grupo": ("bodega__descripcion", "Sin bodega"),
            "vendedor_producto": ("documento__vendedor__nombre", "Sin vendedor"),
            "tarifa_iva_producto": ("impuesto_iva__descripcion", "Sin tarifa IVA"),
            "tipo_bodega_um": ("producto__tipo_inventario__descripcion", "Sin tipo"),
            "tipo_documento": ("documento__tipo_de_documento__descripcion", "Sin tipo"),
            "cliente_producto": ("documento__tercero__descripcion", "Sin cliente"),
            "medios_publicitarios": (
                "documento__tercero__medio_publicitario__descripcion",
                "Sin medio",
            ),
        }

        if agrupado_por == "informe_fiscal":
            desc = item.get("impuesto_iva__descripcion") or "Sin tarifa"
            porcentaje = item.get("impuesto_iva__porcentaje", 0)
            return f"{desc} ({porcentaje}%)"

        field, default = mapping.get(agrupado_por, (None, "Desconocido"))
        return item.get(field) or default if field else "Desconocido"

    @staticmethod
    def _obtener_agrupacion2(item: Dict, agrupado_por: str) -> Optional[str]:
        mapping = {
            "almacen_producto": "producto_id",
            "bodega_grupo": "producto__grupo_id",
            "vendedor_producto": "producto_id",
            "tarifa_iva_producto": "producto_id",
            "tipo_bodega_um": "bodega_id",
            "tipo_documento": "documento_id",
            "cliente_producto": "producto_id",
            "informe_fiscal": "producto_id",
        }

        if agrupado_por == "producto_fecha":
            fecha = item.get("documento__fecha")
            return str(fecha) if fecha else None

        field = mapping.get(agrupado_por)
        return str(item.get(field, "")) if field else None

    @staticmethod
    def _obtener_agrupacion2_desc(item: Dict, agrupado_por: str) -> Optional[str]:
        if agrupado_por in ("almacen_producto", "informe_fiscal"):
            codigo = item.get("producto__codigo", "")
            desc = item.get("producto__descripcion", "Sin producto")
            return f"{codigo} - {desc}" if codigo else desc

        if agrupado_por == "producto_fecha":
            fecha = item.get("documento__fecha")
            return fecha.strftime("%Y/%m/%d") if fecha else None

        if agrupado_por == "tipo_bodega_um":
            bodega = item.get("bodega__descripcion") or ""
            um = item.get("producto__unidad_medida__descripcion") or ""
            return f"{bodega} / {um}" if bodega and um else bodega or um

        if agrupado_por == "tipo_documento":
            return ResumenVentasService._etiqueta_documento_informe(item)

        mapping = {
            "bodega_grupo": ("producto__grupo__descripcion", "Sin grupo"),
            "vendedor_producto": ("producto__descripcion", "Sin producto"),
            "tarifa_iva_producto": ("producto__descripcion", "Sin producto"),
            "tipo_documento": ("documento_id", "-"),
            "cliente_producto": ("producto__descripcion", "Sin producto"),
        }

        if agrupado_por in mapping:
            field, default = mapping[agrupado_por]
            value = item.get(field)
            return str(value) if value else default

        return None

    @classmethod
    def _restar_notas_credito(
        cls,
        ventas_dto: List[VentaAgrupacionDTO],
        fecha_desde: date,
        fecha_hasta: date,
        params: ResumenVentasParamsDTO,
    ) -> None:
        """Resta las notas crédito de los totales de ventas (mutación in-place).

        Usa _clave_match (basada en todos los campos reales de agrupación) para hacer el
        match preciso entre FV y NC, evitando colisiones en agrupaciones compuestas.

        No aplica para agrupación 'tipo_documento' (NC y FV tienen tipo_doc_id y
        documento_id diferentes, no hay match posible).
        """
        # Verificar que la agrupación soporta resta de NC
        if params.agrupado_por == "tipo_documento":
            logger.info("Resta de NC no aplica para agrupación 'tipo_documento'")
            return

        tipos_nc = list(
            TipoDocumento.objects.filter(
                clase_documento=CLASE_DOCUMENTO_NOTA_CREDITO, activo=True
            ).values_list("id", flat=True)
        )

        if not tipos_nc:
            return

        params_nc = ResumenVentasParamsDTO(
            fecha_desde=params.fecha_desde,
            fecha_hasta=params.fecha_hasta,
            agrupado_por=params.agrupado_por,
            documento_ids=tipos_nc,
            tercero_id=params.tercero_id,
            producto_id=params.producto_id,
            proveedor_id=params.proveedor_id,
            referencia=params.referencia,
            vendedor_ids=params.vendedor_ids,
            forma_pago_ids=params.forma_pago_ids,
            grupo_ids=params.grupo_ids,
            subgrupo_ids=params.subgrupo_ids,
            bodega_ids=params.bodega_ids,
            restar_notas_credito=False,
            incluir_impuestos=params.incluir_impuestos,
        )

        nc_raw = cls._ejecutar_query_ventas(fecha_desde, fecha_hasta, params_nc)
        nc_dto = cls._procesar_datos_ventas(nc_raw, params.agrupado_por)

        # Crear diccionario de NC por clave de match (todos los campos reales)
        nc_por_clave = {}
        for nc in nc_dto:
            if nc._clave_match is not None:
                nc_por_clave[nc._clave_match] = nc

        # Usar el método restar del dataclass
        for venta in ventas_dto:
            if venta._clave_match is None:
                continue
            nc = nc_por_clave.get(venta._clave_match)
            if nc:
                venta.restar(nc)

    @classmethod
    def _filtro_items_ventas(
        cls, fecha_desde: date, fecha_hasta: date, params: ResumenVentasParamsDTO
    ) -> Q:
        """
        Filtro de ítems compartido entre query de ventas y totales por forma de pago.
        """
        filtro = Q(
            documento__tipo_de_documento_id__in=params.documento_ids,
            documento__fecha__gte=fecha_desde,
            documento__fecha__lte=fecha_hasta,
            documento__estado_edicion=ESTADO_EDICION_CONFIRMADO,
            documento__anulado=False,
        )

        if params.tercero_id:
            filtro &= Q(documento__tercero_id=params.tercero_id)
        if params.producto_id:
            filtro &= Q(producto_id=params.producto_id)
        if params.referencia:
            filtro &= Q(producto__referencia__icontains=params.referencia)
        if params.vendedor_ids:
            filtro &= Q(documento__vendedor_id__in=params.vendedor_ids)
        if params.forma_pago_ids:
            filtro &= cls._filtro_formas_pago(params.forma_pago_ids)
        if params.grupo_ids:
            filtro &= Q(producto__grupo__in=params.grupo_ids)
        if params.subgrupo_ids:
            filtro &= Q(producto__subgrupo__in=params.subgrupo_ids)
        if params.bodega_ids:
            filtro &= Q(bodega_id__in=params.bodega_ids)

        return filtro

    @staticmethod
    def _monto_pago_reporte(pago: DocumentoPago, incluir_impuestos: bool) -> Decimal:
        """Monto del pago alineado con el total del informe.

        Incluye propina (POS la guarda aparte en ``valor_propina``) y, si el informe
        excluye impuestos, prorratea el cobro a base gravable.
        """
        monto = Decimal(str(pago.valor_pago or 0)) + Decimal(
            str(pago.valor_propina or 0)
        )
        documento = pago.documento
        if (
            not incluir_impuestos
            and documento.tot_gran_total
            and documento.tot_gran_total > 0
        ):
            ratio = Decimal(str(documento.tot_valor_total or 0)) / Decimal(
                str(documento.tot_gran_total)
            )
            monto = (monto * ratio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return monto

    @classmethod
    def _ventas_por_documento(
        cls,
        fecha_desde: date,
        fecha_hasta: date,
        params: ResumenVentasParamsDTO,
    ) -> Dict[int, Decimal]:
        """
        Total de ventas del informe por documento (misma base que total_general).
        """
        filtro = cls._filtro_items_ventas(fecha_desde, fecha_hasta, params)
        qs = DocumentoItem.objects.filter(filtro)
        if params.forma_pago_ids:
            qs = cls._anotar_factor_forma_pago(qs, params.forma_pago_ids)

        campo_total = (
            "tot_gran_total" if params.incluir_impuestos else "tot_valor_total"
        )
        decimal_out = DecimalField(max_digits=24, decimal_places=6)
        total_expr = (
            cls._sum_campo_con_factor(campo_total, bool(params.forma_pago_ids))
            if params.forma_pago_ids
            else Coalesce(
                Sum(campo_total), Value(Decimal("0"), output_field=decimal_out)
            )
        )

        return {
            row["documento_id"]: row["total"] or Decimal("0")
            for row in qs.values("documento_id").annotate(total=total_expr)
        }

    @classmethod
    def _calcular_totales_formas_pago(
        cls,
        fecha_desde: date,
        fecha_hasta: date,
        params: ResumenVentasParamsDTO,
        totales: TotalesVentasDTO,
    ) -> Dict[str, Any]:
        """Totales por forma de pago para el PDF.

        Sin filtro de formas: muestra todas las usadas en el alcance del informe.
        Con filtro: solo las formas seleccionadas.

        Los montos se prorratean por documento para que la suma coincida con
        ``totales.total_general`` (propinas, redondeos y notas crédito).
        """
        ventas_por_doc = cls._ventas_por_documento(fecha_desde, fecha_hasta, params)
        if not ventas_por_doc:
            return {"items": [], "hay_datos": False, "total_formas": 0}

        documento_ids = list(ventas_por_doc.keys())
        totales_por_forma: Dict[int, Dict[str, Any]] = {}
        docs_con_pagos: set[int] = set()
        formas_filtradas = set(params.forma_pago_ids or [])

        pagos = list(
            cls._qs_pagos_documento_venta()
            .filter(documento_id__in=documento_ids)
            .select_related("forma_pago", "documento")
        )

        pagos_por_doc: Dict[int, List[DocumentoPago]] = {}
        for pago in pagos:
            forma_id = pago.forma_pago_id
            if formas_filtradas and forma_id not in formas_filtradas:
                continue
            pagos_por_doc.setdefault(pago.documento_id, []).append(pago)

        for documento_id, pagos_doc in pagos_por_doc.items():
            ventas_doc = ventas_por_doc.get(documento_id, Decimal("0"))
            if ventas_doc <= 0:
                continue

            docs_con_pagos.add(documento_id)
            montos_brutos = [
                cls._monto_pago_reporte(pago, params.incluir_impuestos)
                for pago in pagos_doc
            ]
            total_bruto = sum(montos_brutos, Decimal("0"))

            for pago, monto_bruto in zip(pagos_doc, montos_brutos):
                forma_id = pago.forma_pago_id
                if total_bruto > 0:
                    monto = (ventas_doc * monto_bruto / total_bruto).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                else:
                    monto = Decimal("0")

                if forma_id not in totales_por_forma:
                    totales_por_forma[forma_id] = {
                        "nombre": pago.forma_pago.descripcion,
                        "total": Decimal("0"),
                    }
                totales_por_forma[forma_id]["total"] += monto

        campo_total_doc = (
            "tot_gran_total" if params.incluir_impuestos else "tot_valor_total"
        )
        docs_sin_pago = (
            Documento.objects.filter(id__in=documento_ids)
            .exclude(id__in=docs_con_pagos)
            .select_related("forma_de_pago")
        )

        for documento in docs_sin_pago:
            forma_id = documento.forma_de_pago_id
            if not forma_id:
                continue
            if formas_filtradas and forma_id not in formas_filtradas:
                continue

            monto = (
                ventas_por_doc.get(documento.id)
                or getattr(documento, campo_total_doc)
                or Decimal("0")
            )
            if forma_id not in totales_por_forma:
                totales_por_forma[forma_id] = {
                    "nombre": documento.forma_de_pago.descripcion,
                    "total": Decimal("0"),
                }
            totales_por_forma[forma_id]["total"] += monto

        items_raw = sorted(
            totales_por_forma.values(), key=lambda item: item["total"], reverse=True
        )
        suma_formas = sum(item["total"] for item in items_raw)
        total_general_dec = totales.total_general or Decimal("0")

        if suma_formas > 0 and total_general_dec != suma_formas:
            factor = total_general_dec / suma_formas
            for item in items_raw:
                item["total"] = (item["total"] * factor).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )

        total_general = float(total_general_dec) if total_general_dec else 0.0

        items = []
        for item in items_raw:
            valor = float(item["total"])
            porcentaje = (valor / total_general * 100) if total_general > 0 else 0
            items.append(
                {
                    "nombre": item["nombre"][:40],
                    "valor": valor,
                    "valor_fmt": formato_colombiano(item["total"], decimales=0),
                    "porcentaje": round(porcentaje, 1),
                }
            )

        return {
            "items": items,
            "hay_datos": len(items) > 0,
            "total_formas": len(items),
        }

    @staticmethod
    def _calcular_top_10(
        ventas_dto: List[VentaAgrupacionDTO], totales: TotalesVentasDTO
    ) -> Dict:
        """
        Calcula el Top 10 de productos/grupos para gráficos.
        """
        if not ventas_dto:
            return {"items": [], "hay_datos": False}

        # Ordenar por total descendente y tomar top 10
        ventas_ordenadas = sorted(ventas_dto, key=lambda v: v.total, reverse=True)[:10]

        items = []
        total_top_10 = sum(v.total for v in ventas_ordenadas)

        # Precalcular total_general como float para evitar conversiones repetidas
        total_general = float(totales.total_general) if totales.total_general else 0.0

        for venta in ventas_ordenadas:
            porcentaje = (
                (float(venta.total) / total_general * 100) if total_general > 0 else 0
            )
            items.append(
                {
                    "nombre": venta.agrupacion1_desc[:40],  # Truncar nombre largo
                    "valor": float(venta.total),
                    "valor_fmt": formato_colombiano(venta.total, decimales=0),
                    "porcentaje": round(porcentaje, 1),
                }
            )

        # Calcular "Otros" si hay más de 10 items
        if len(ventas_dto) > 10:
            otros_total = totales.total_general - total_top_10
            otros_porcentaje = (
                (float(otros_total) / total_general * 100) if total_general > 0 else 0
            )
            items.append(
                {
                    "nombre": "Otros",
                    "valor": float(otros_total),
                    "valor_fmt": formato_colombiano(otros_total, decimales=0),
                    "porcentaje": round(otros_porcentaje, 1),
                }
            )

        return {
            "items": items,
            "hay_datos": len(items) > 0,
            "total_items": len(ventas_dto),
        }

    @staticmethod
    def calcular_distribucion_agrupacion1(
        ventas_dto: List[VentaAgrupacionDTO],
    ) -> List[Dict[str, Any]]:
        """Calcula la distribución de ventas agrupada por agrupacion1.

        Centraliza la lógica de agrupación para gráficos de distribución,
        evitando duplicación entre servicios de exportación (PDF/Excel).

        Args:
            ventas_dto: Lista de ventas agrupadas.

        Returns:
            Lista de dicts con 'nombre' y 'total', ordenados por total descendente.
        """
        distribucion_map: Dict[str, float] = {}
        for v in ventas_dto:
            desc = v.agrupacion1_desc or "Sin agrupación"
            distribucion_map[desc] = distribucion_map.get(desc, 0.0) + float(v.total)

        return [
            {"nombre": nombre, "total": total_val}
            for nombre, total_val in sorted(
                distribucion_map.items(), key=lambda x: x[1], reverse=True
            )
        ]
