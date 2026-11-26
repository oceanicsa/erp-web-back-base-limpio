"""
Saldos Resumido Service
=======================
Genera el informe PDF de Saldos Resumidos de inventario.

Este servicio proporciona:
- Exportación de saldos consolidados por bodega.
- Soporte para rangos de periodos (año/mes).
- Filtros por producto, grupo, subgrupo, tipo de inventario, etc.
- Gráficos de distribución por bodega.

Fórmulas de Cálculo:
--------------------
1. **Saldo Total por Bodega**:
   - Total Cantidad = Σ(saldo_total) para todos los periodos en el rango
   - Total Costo = Σ(costo_total) para todos los periodos en el rango

2. **Totales Generales**:
   - Total General Cantidad = Σ(Total Cantidad de todas las bodegas)
   - Total General Costo = Σ(Total Costo de todas las bodegas)

3. **Porcentaje de Distribución**:
   - Porcentaje Bodega = (Total Cantidad Bodega / Total General Cantidad) × 100
"""

import logging
import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Optional

from django.db.models import Max, Q, Sum
from django.http import HttpResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.core.constants.informe_chart_colors import INFORME_DONA_PALETTE
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import SaldoProducto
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
class BodegaSaldoResumidoDTO:
    """
    Información de saldo resumido por bodega (Data Transfer Object).

    Attributes:
        codigo: Código de la bodega.
        descripcion: Descripción de la bodega.
        cantidad: Cantidad total consolidada.
        cantidad_fmt: Cantidad formateada.
        valor_historico: Valor histórico total.
        valor_historico_fmt: Valor histórico formateado.
    """

    codigo: str
    descripcion: str
    cantidad: float
    cantidad_fmt: str
    valor_historico: float
    valor_historico_fmt: str

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {
            "codigo": self.codigo,
            "descripcion": self.descripcion,
            "cantidad": self.cantidad,
            "cantidad_fmt": self.cantidad_fmt,
            "valor_historico": self.valor_historico,
            "valor_historico_fmt": self.valor_historico_fmt,
        }


@dataclass
class FiltrosResumidoDTO:
    """
    Filtros para el informe de Saldos Resumidos (Data Transfer Object).

    Attributes:
        periodo_desde: Periodo inicial formateado.
        periodo_hasta: Periodo final formateado.
        bodegas: Nombres de bodegas seleccionadas.
        producto: Producto específico.
        referencia: Referencia del producto.
        grupos: Lista de grupos.
        subgrupos: Lista de subgrupos.
        tipos_inventario: Lista de tipos de inventario.
        unidades_medida: Lista de unidades de medida.
    """

    periodo_desde: str
    periodo_hasta: str
    bodegas: Optional[str] = None
    producto: Optional[str] = None
    referencia: Optional[str] = None
    grupos: Optional[str] = None
    subgrupos: Optional[str] = None
    tipos_inventario: Optional[str] = None
    unidades_medida: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {
            "periodo_desde": self.periodo_desde,
            "periodo_hasta": self.periodo_hasta,
            "bodegas": self.bodegas,
            "producto": self.producto,
            "referencia": self.referencia,
            "grupos": self.grupos,
            "subgrupos": self.subgrupos,
            "tipos_inventario": self.tipos_inventario,
            "unidades_medida": self.unidades_medida,
        }


@dataclass
class SaldosResumidoParamsDTO:
    """
    Parámetros de entrada para generar el informe de Saldos Resumidos (Data Transfer Object).

    Attributes:
        periodo_anio: Año del periodo inicial.
        periodo_mes: Mes del periodo inicial (1-12).
        bodegas_ids: Lista de IDs de bodegas a incluir.
        periodo_hasta_anio: Año del periodo final (opcional).
        periodo_hasta_mes: Mes del periodo final (opcional).
        producto_id: ID de producto específico (opcional).
        referencia: Texto de referencia para filtrar (opcional).
        grupo_ids: Lista de IDs de grupos (opcional).
        subgrupo_ids: Lista de IDs de subgrupos (opcional).
        tipo_inventario_ids: Lista de IDs de tipos de inventario (opcional).
        unidad_medida_ids: Lista de IDs de unidades de medida (opcional).
    """

    periodo_anio: int
    periodo_mes: int
    bodegas_ids: List[int]
    periodo_hasta_anio: Optional[int] = None
    periodo_hasta_mes: Optional[int] = None
    producto_id: Optional[int] = None
    referencia: Optional[str] = None
    grupo_ids: Optional[List[int]] = None
    subgrupo_ids: Optional[List[int]] = None
    tipo_inventario_ids: Optional[List[int]] = None
    unidad_medida_ids: Optional[List[int]] = None


@dataclass
class SaldosResumidoDatosDTO:
    """
    Datos calculados del informe de Saldos Resumidos, compartidos entre exportadores (PDF, Excel).

    Centraliza toda la lógica de cálculo para evitar duplicación entre formatos
    de exportación (DRY). Cada exportador solo se encarga de la presentación.
    """

    bodegas_data: List[Dict]
    total_cantidad: float
    total_costo: float
    filtros_display: Dict
    empresa: Dict
    fecha_corte: date
    num_bodegas: int
    bodegas_badge_fmt: str
    periodo_anio: int
    periodo_mes: int
    periodo_hasta_anio: int
    periodo_hasta_mes: int


class SaldosResumidoService:
    """
    Servicio para generar el informe PDF de Saldos Resumidos.

    Muestra los saldos consolidados por bodega con gráfico de distribución,
    permitiendo filtrar por rango de periodos y características de productos.
    """

    # =========================================================================
    # CONSTANTES: Paleta de colores para gráficos
    # =========================================================================

    PALETA_COLORES = INFORME_DONA_PALETTE

    # =========================================================================
    # CÁLCULO COMÚN: Datos compartidos entre PDF y Excel
    # =========================================================================

    @classmethod
    def calcular_datos(
        cls,
        request,
        params: SaldosResumidoParamsDTO,
    ) -> "SaldosResumidoDatosDTO":
        """
        Calcula todos los datos del informe de Saldos Resumidos.

        Centraliza la normalización de periodos, obtención de bodegas,
        cálculo de saldos, totales y filtros. Usado tanto por el exportador
        PDF como el Excel.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con parámetros de filtrado.

        Returns:
            SaldosResumidoDatosDTO con todos los datos calculados.

        Raises:
            ValueError: Si no hay bodegas válidas o no hay saldos.
        """
        from calendar import monthrange

        # --- Normalizar periodos ---
        periodo_hasta_anio = params.periodo_hasta_anio or params.periodo_anio
        periodo_hasta_mes = params.periodo_hasta_mes or params.periodo_mes
        fecha_corte = min(
            date(
                periodo_hasta_anio,
                periodo_hasta_mes,
                monthrange(periodo_hasta_anio, periodo_hasta_mes)[1],
            ),
            date.today(),
        )

        # --- Obtener bodegas válidas ---
        bodegas_qs = cls._obtener_bodegas_validas(params.bodegas_ids)

        # --- Generar lista de periodos ---
        periodos = cls._generar_lista_periodos(
            params.periodo_anio,
            params.periodo_mes,
            periodo_hasta_anio,
            periodo_hasta_mes,
        )

        # --- Calcular saldos por bodega ---
        bodegas_data, total_cantidad, total_costo = cls._calcular_saldos_por_bodega(
            bodegas_qs,
            periodos,
            params.producto_id,
            params.referencia,
            params.grupo_ids,
            params.subgrupo_ids,
            params.tipo_inventario_ids,
            params.unidad_medida_ids,
            bodegas_ids=params.bodegas_ids,
        )

        # --- Ordenar bodegas ---
        bodegas_data.sort(key=lambda x: x["descripcion"].lower())

        # --- Obtener datos de empresa ---
        empresa = cls._get_datos_empresa(request)

        # --- Construir filtros para mostrar ---
        filtros_prod = {
            "producto_id": params.producto_id,
            "referencia": params.referencia,
            "grupo_ids": params.grupo_ids,
            "subgrupo_ids": params.subgrupo_ids,
            "tipo_inventario_ids": params.tipo_inventario_ids,
            "unidad_medida_ids": params.unidad_medida_ids,
        }
        filtros_display = cls._saldos_resumido_filtros_context(
            params.periodo_anio,
            params.periodo_mes,
            periodo_hasta_anio,
            periodo_hasta_mes,
            params.bodegas_ids,
            bodegas_qs,
            **filtros_prod,
        )

        num_bodegas = len(bodegas_data)
        bodegas_badge_fmt = (
            f"{num_bodegas} bodega" if num_bodegas == 1 else f"{num_bodegas} bodegas"
        )

        return SaldosResumidoDatosDTO(
            bodegas_data=bodegas_data,
            total_cantidad=float(total_cantidad),
            total_costo=float(total_costo),
            filtros_display=filtros_display,
            empresa=empresa,
            fecha_corte=fecha_corte,
            num_bodegas=num_bodegas,
            bodegas_badge_fmt=bodegas_badge_fmt,
            periodo_anio=params.periodo_anio,
            periodo_mes=params.periodo_mes,
            periodo_hasta_anio=periodo_hasta_anio,
            periodo_hasta_mes=periodo_hasta_mes,
        )

    # =========================================================================
    # MÉTODO PRINCIPAL: Exportación a PDF
    # =========================================================================

    @classmethod
    def export_saldos_resumido_pdf(
        cls,
        request,
        params: SaldosResumidoParamsDTO,
    ) -> HttpResponse:
        """
        Genera el PDF del informe de Saldos Resumidos.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado y configuración.

        Returns:
            HttpResponse con el PDF generado.

        Raises:
            ValueError: Si no hay bodegas válidas o no hay saldos.
        """
        # --- Calcular todos los datos (uso compartido con Excel) ---
        d = cls.calcular_datos(request, params)

        # --- Datos exclusivos del PDF ---
        logo_ctx = DocumentoImpresionService.get_logo_context(request)

        # Agregar datos de gráfico SVG (exclusivo PDF)
        bodegas_data_pdf = list(d.bodegas_data)
        cls._agregar_datos_grafico(bodegas_data_pdf, d.total_cantidad)

        # --- Construir contexto para el template ---
        context = {
            "empresa": d.empresa,
            **logo_ctx,
            "fecha_generacion": datetime.now(),
            "filtros": d.filtros_display,
            "bodegas": bodegas_data_pdf,
            "total_bodegas": d.num_bodegas,
            "bodegas_badge_fmt": d.bodegas_badge_fmt,
            "total_general_cantidad": d.total_cantidad,
            "total_general_cantidad_fmt": formato_colombiano(d.total_cantidad),
            "total_general_cantidad_longitud": len(
                formato_colombiano(d.total_cantidad)
            ),
            "total_general_costo": d.total_costo,
            "total_general_costo_fmt": formato_colombiano(d.total_costo),
            "total_general_costo_longitud": len(formato_colombiano(d.total_costo)),
        }

        # --- Generar PDF ---
        html = render_to_string("pdf_templates/saldos_resumido.html", context)
        response = HttpResponse(
            HTML(string=html, base_url=".").write_pdf(), content_type="application/pdf"
        )
        response["Content-Disposition"] = (
            f'inline; filename="saldos_resumido_{d.fecha_corte:%Y%m%d}.pdf"'
        )
        return response

    # =========================================================================
    # MÉTODOS DE VALIDACIÓN Y OBTENCIÓN DE DATOS
    # =========================================================================

    @classmethod
    def _obtener_bodegas_validas(cls, bodegas_ids: Optional[List[int]]):
        """
        Obtiene las bodegas válidas que manejan existencias.

        Raises:
            ValueError: Si no hay bodegas válidas.
        """
        filtro_bodegas = {"maneja_existencias": True, "activo": True}
        if bodegas_ids:
            filtro_bodegas["id__in"] = bodegas_ids

        bodegas_qs = (
            Bodega.objects.filter(**filtro_bodegas)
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
    def _generar_lista_periodos(
        cls,
        periodo_anio: int,
        periodo_mes: int,
        periodo_hasta_anio: int,
        periodo_hasta_mes: int,
    ) -> List[tuple]:
        """
        Genera la lista de todos los periodos (año, mes) en el rango.

        Returns:
            Lista de tuplas (año, mes).
        """
        periodos = []
        anio_actual, mes_actual = periodo_anio, periodo_mes

        while (anio_actual, mes_actual) <= (periodo_hasta_anio, periodo_hasta_mes):
            periodos.append((anio_actual, mes_actual))
            mes_actual += 1
            if mes_actual > 12:
                mes_actual = 1
                anio_actual += 1

        return periodos

    # =========================================================================
    # MÉTODOS DE CÁLCULO DE SALDOS
    # =========================================================================

    @classmethod
    def _calcular_saldos_por_bodega(
        cls,
        bodegas_qs,
        periodos: List[tuple],
        producto_id: Optional[int],
        referencia: Optional[str],
        grupo_ids: Optional[List[int]],
        subgrupo_ids: Optional[List[int]],
        tipo_inventario_ids: Optional[List[int]],
        unidad_medida_ids: Optional[List[int]],
        bodegas_ids: Optional[List[int]] = None,
    ) -> tuple:
        """
        Calcula los saldos consolidados por bodega.

        CORRECCIÓN: Cuando no hay registros de saldo en los periodos exactos
        del rango, busca el último saldo disponible anterior al periodo consultado.
        Esto asegura que productos con saldo registrado en meses previos
        (ej: diciembre 2025) se incluyan en reportes de meses posteriores
        (ej: febrero 2026) donde no hubo movimientos.

        Returns:
            Tupla (bodegas_data, total_cantidad, total_costo).
        """
        bodegas_ids_validas = list(bodegas_qs.values_list("id", flat=True))

        # Filtros base de producto
        producto_filtros = Q(
            producto__maneja_existencias=True,
            producto__activo=True,
        )
        if producto_id:
            producto_filtros &= Q(producto_id=producto_id)
        if referencia:
            producto_filtros &= Q(producto__referencia__icontains=referencia)
        if grupo_ids:
            producto_filtros &= Q(producto__grupo_id__in=grupo_ids)
        if subgrupo_ids:
            producto_filtros &= Q(producto__subgrupo_id__in=subgrupo_ids)
        if tipo_inventario_ids:
            producto_filtros &= Q(producto__tipo_inventario_id__in=tipo_inventario_ids)
        if unidad_medida_ids:
            producto_filtros &= Q(producto__unidad_medida_id__in=unidad_medida_ids)

        # El periodo más reciente del rango es el que define el "corte"
        periodo_hasta_anio, periodo_hasta_mes = periodos[-1]

        # Paso 1: Buscar saldos en los periodos exactos del rango (comportamiento original)
        periodos_q = Q()
        for anio, mes in periodos:
            periodos_q |= Q(anio=anio, mes=mes)

        saldos_por_bodega = (
            SaldoProducto.objects.filter(
                periodos_q,
                bodega_id__in=bodegas_ids_validas,
                **{
                    k: v
                    for k, v in {
                        "producto__maneja_existencias": True,
                        "producto__activo": True,
                    }.items()
                },
            )
            .filter(producto_filtros)
            .values("bodega_id")
            .annotate(
                total_cantidad=Sum("saldo_total"),
                total_costo=Sum("costo_total"),
            )
        )
        saldos_map = {item["bodega_id"]: item for item in saldos_por_bodega}

        # Paso 2: Para bodegas sin saldo en los periodos exactos, buscar el último
        # saldo disponible ANTES del periodo consultado (bridging de gaps).
        bodegas_sin_saldo = [
            b_id for b_id in bodegas_ids_validas if b_id not in saldos_map
        ]

        if bodegas_sin_saldo:
            # Buscar el último periodo con saldo registrado antes del periodo_hasta
            # para cada bodega que no tuvo datos en los periodos exactos.
            filtro_anterior = Q(
                bodega_id__in=bodegas_sin_saldo,
            ) & (
                Q(anio__lt=periodo_hasta_anio)
                | Q(anio=periodo_hasta_anio, mes__lte=periodo_hasta_mes)
            )

            # Obtener el último saldo por producto/bodega usando el periodo más reciente
            # Encontrar el max (anio, mes) por bodega
            ultimo_periodo_por_bodega = (
                SaldoProducto.objects.filter(filtro_anterior)
                .filter(producto_filtros)
                .values("bodega_id")
                .annotate(max_anio=Max("anio"))
            )

            for entry in ultimo_periodo_por_bodega:
                bod_id = entry["bodega_id"]
                max_anio = entry["max_anio"]

                # Dentro de ese año, encontrar el mes más reciente
                max_mes_qs = (
                    SaldoProducto.objects.filter(
                        bodega_id=bod_id,
                        anio=max_anio,
                    )
                    .filter(producto_filtros)
                    .filter(
                        Q(anio__lt=periodo_hasta_anio)
                        | Q(anio=periodo_hasta_anio, mes__lte=periodo_hasta_mes)
                    )
                    .aggregate(max_mes=Max("mes"))
                )
                max_mes = max_mes_qs["max_mes"]

                if max_mes:
                    # Sumar los saldos de ese último periodo para esta bodega
                    saldo_historico = (
                        SaldoProducto.objects.filter(
                            bodega_id=bod_id,
                            anio=max_anio,
                            mes=max_mes,
                        )
                        .filter(producto_filtros)
                        .aggregate(
                            total_cantidad=Sum("saldo_total"),
                            total_costo=Sum("costo_total"),
                        )
                    )
                    cant = saldo_historico["total_cantidad"]
                    costo = saldo_historico["total_costo"]
                    if cant or costo:
                        saldos_map[bod_id] = {
                            "bodega_id": bod_id,
                            "total_cantidad": cant,
                            "total_costo": costo,
                        }

        # Construir datos de bodegas (incluye cantidad=0 si hay valor, o fila en cero
        # cuando la bodega fue filtrada explícitamente y no tiene saldo en el periodo).
        bodegas_data = []
        total_cantidad = Decimal("0")
        total_costo = Decimal("0")
        bodegas_filtradas_explicitamente = (
            bodegas_ids is not None and len(bodegas_ids) > 0
        )

        for bodega in bodegas_qs:
            totales = saldos_map.get(bodega.id)
            cantidad = Decimal(str((totales or {}).get("total_cantidad") or 0))
            costo = Decimal(str((totales or {}).get("total_costo") or 0))

            incluir = cantidad != 0 or costo != 0
            if not incluir and bodegas_filtradas_explicitamente:
                incluir = True

            if not incluir:
                continue

            bodegas_data.append(
                {
                    "codigo": bodega.prefijo,
                    "descripcion": bodega.descripcion,
                    "cantidad": float(cantidad),
                    "cantidad_fmt": formato_colombiano(float(cantidad)),
                    "valor_historico": float(costo),
                    "valor_historico_fmt": formato_colombiano(float(costo)),
                }
            )

            total_cantidad += cantidad
            total_costo += costo

        if not bodegas_data:
            logger.info(
                f"No se encontraron saldos para periodos {periodos} con filtros aplicados"
            )

        return bodegas_data, total_cantidad, total_costo

    # =========================================================================
    # MÉTODOS AUXILIARES: Obtención de datos de empresa
    # =========================================================================

    @classmethod
    def _get_datos_empresa(cls, request) -> Dict:
        """
        Obtiene los datos de la empresa del usuario.

        Returns:
            Dict con datos de la empresa o valores por defecto.
        """
        if not request or not hasattr(request, "user"):
            return cls._get_empresa_default()

        usuario = request.user
        if not hasattr(usuario, "empresa") or not usuario.empresa:
            return cls._get_empresa_default()

        empresa = usuario.empresa

        # Actividad económica
        actividad_economica = ""
        try:
            if hasattr(empresa, "actividad_economica") and empresa.actividad_economica:
                actividad_economica = (
                    empresa.actividad_economica.codigo
                    if hasattr(empresa.actividad_economica, "codigo")
                    else str(empresa.actividad_economica)
                )
        except Exception:
            actividad_economica = ""

        # Responsabilidades DIAN
        responsabilidad = ""
        try:
            if hasattr(empresa, "regimen") and empresa.regimen:
                responsabilidad = str(empresa.regimen)
        except Exception:
            responsabilidad = ""

        return {
            "razon_social": empresa.razon_social or "N/A",
            "nit": empresa.nit or "N/A",
            "direccion": empresa.direccion or "N/A",
            "telefono": empresa.telefono or "N/A",
            "email": empresa.email or "N/A",
            "actividad_economica": actividad_economica or "N/A",
            "responsabilidad": responsabilidad or "N/A",
        }

    @classmethod
    def _get_empresa_default(cls) -> Dict:
        """Retorna datos de empresa por defecto cuando el usuario no tiene empresa asignada."""
        return {
            "razon_social": "N/A",
            "nit": "N/A",
            "direccion": "N/A",
            "telefono": "N/A",
            "email": "N/A",
            "actividad_economica": "N/A",
            "responsabilidad": "N/A",
        }

    # =========================================================================
    # MÉTODOS DE FILTROS: Construcción de contexto para templates
    # =========================================================================

    @classmethod
    def _saldos_resumido_filtros_context(
        cls,
        periodo_anio: int,
        periodo_mes: int,
        periodo_hasta_anio: int,
        periodo_hasta_mes: int,
        bodegas_ids: Optional[List[int]],
        bodegas_qs,
        producto_id: Optional[int] = None,
        referencia: Optional[str] = None,
        grupo_ids: Optional[List[int]] = None,
        subgrupo_ids: Optional[List[int]] = None,
        tipo_inventario_ids: Optional[List[int]] = None,
        unidad_medida_ids: Optional[List[int]] = None,
    ) -> Dict:
        """
        Construye el contexto de filtros para el template PDF.

        Returns:
            Diccionario con periodos y nombres de filtros aplicados.
        """
        # Determinar si se seleccionaron todas las bodegas
        total_bodegas = Bodega.objects.filter(
            maneja_existencias=True, activo=True
        ).count()
        if bodegas_ids and len(bodegas_ids) >= total_bodegas:
            bodegas_nombres = ["Todas las bodegas"]
        elif bodegas_ids:
            bodegas_nombres = list(bodegas_qs.values_list("descripcion", flat=True))
        else:
            bodegas_nombres = []

        # Datos del producto específico (si aplica)
        prod = None
        if producto_id:
            prod = (
                Producto.objects.select_related(
                    "grupo", "subgrupo", "tipo_inventario", "unidad_medida"
                )
                .only(
                    "id",
                    "codigo",
                    "descripcion",
                    "referencia",
                    "activo",
                    "grupo__descripcion",
                    "subgrupo__descripcion",
                    "tipo_inventario__descripcion",
                    "unidad_medida__descripcion",
                )
                .filter(id=producto_id)
                .first()
            )

            # Validar si el producto está inactivo
            if prod and not prod.activo:
                logger.warning(
                    f"Intento de generar reporte con producto inactivo: {prod.codigo} - {prod.descripcion}"
                )

        # Preparar valores formateados
        periodo_desde = f"{periodo_anio}/{periodo_mes}"
        periodo_hasta_str = f"{periodo_hasta_anio}/{periodo_hasta_mes}"
        bodegas_nombres_str = ", ".join(bodegas_nombres) if bodegas_nombres else None

        grupos_list = (
            list(
                Grupo.objects.filter(id__in=grupo_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
            if grupo_ids and not producto_id
            else []
        )
        subgrupos_list = (
            list(
                Subgrupo.objects.filter(id__in=subgrupo_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
            if subgrupo_ids and not producto_id
            else []
        )
        tipos_inv_list = (
            list(
                TipoDeInventario.objects.filter(id__in=tipo_inventario_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
            if tipo_inventario_ids and not producto_id
            else []
        )
        unidades_list = (
            list(
                UnidadDeMedida.objects.filter(id__in=unidad_medida_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
            if unidad_medida_ids and not producto_id
            else []
        )

        # Usar DTO para estructura de filtros
        filtros_dto = FiltrosResumidoDTO(
            periodo_desde=periodo_desde,
            periodo_hasta=periodo_hasta_str,
            bodegas=bodegas_nombres_str,
            producto=f"{prod.codigo} - {prod.descripcion}" if prod else None,
            referencia=referencia if not producto_id else None,
            grupos=", ".join(grupos_list) if grupos_list else None,
            subgrupos=", ".join(subgrupos_list) if subgrupos_list else None,
            tipos_inventario=", ".join(tipos_inv_list) if tipos_inv_list else None,
            unidades_medida=", ".join(unidades_list) if unidades_list else None,
        )

        # Agregar campos adicionales que no están en el DTO pero son necesarios para el contexto
        filtros_dict = filtros_dto.to_dict()
        filtros_dict.update(
            {
                "periodo": periodo_desde,
                "periodo_anio": periodo_anio,
                "periodo_mes": periodo_mes,
                "periodo_hasta_anio": periodo_hasta_anio,
                "periodo_hasta_mes": periodo_hasta_mes,
                "bodegas_nombres": bodegas_nombres,
                "producto_nombre": (
                    f"{prod.codigo} - {prod.descripcion}" if prod else None
                ),
                "producto_grupo": (
                    prod.grupo.descripcion if prod and prod.grupo else None
                ),
                "producto_subgrupo": (
                    prod.subgrupo.descripcion if prod and prod.subgrupo else None
                ),
                "producto_tipo_inventario": (
                    prod.tipo_inventario.descripcion
                    if prod and prod.tipo_inventario
                    else None
                ),
                "producto_unidad_medida": (
                    prod.unidad_medida.descripcion
                    if prod and prod.unidad_medida
                    else None
                ),
                "producto_referencia": prod.referencia if prod else None,
                "grupos_nombres": grupos_list,
                "subgrupos_nombres": subgrupos_list,
                "tipos_inventario_nombres": tipos_inv_list,
                "unidades_medida_nombres": unidades_list,
            }
        )

        return filtros_dict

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
        """
        Genera el path SVG para un arco de dona.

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
        cls, items: List[Dict], total: Decimal, campo_valor: str = "cantidad"
    ):
        """
        Agrega datos de gráfico (porcentaje, arc_path, colores) a cada item.

        Args:
            items: Lista de items a procesar.
            total: Total para calcular porcentajes.
            campo_valor: Nombre del campo con el valor numérico.
        """
        angulo_acumulado = 0

        for i, item in enumerate(items):
            valor = item.get(campo_valor, 0)
            # Fórmula: Porcentaje = (Valor / Total) × 100
            porcentaje = (valor / float(total) * 100) if total > 0 else 0
            # Fórmula: Ángulo del segmento = (Porcentaje / 100) × 360°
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
