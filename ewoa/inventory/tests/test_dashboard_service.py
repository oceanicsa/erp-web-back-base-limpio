"""Pruebas unitarias para DashboardService.

Cubre los 9 métodos del servicio de dashboard:
1. _obtener_tipos_venta             — Filtrado de tipos de documento de venta
2. obtener_ventas_kpi               — KPIs de ventas (hoy, mes, año)
3. obtener_inventario_kpi           — KPIs de inventario (valor, stock, productos)
4. obtener_ventas_semana            — Ventas diarias de los últimos 7 días
5. obtener_ventas_mensuales         — Ventas agrupadas por mes
6. obtener_tendencia_ventas_general — Variación porcentual vs mes anterior
7. obtener_productos_mas_vendidos   — Top productos por cantidad vendida
8. obtener_categorias_inventario    — Categorías ordenadas por ventas
9. obtener_bodegas_top_ventas       — Bodegas con más ventas

Además incluye pruebas de integración para los endpoints del DashboardViewSet.
"""

# pylint: disable=protected-access,too-many-arguments,too-many-public-methods
# pylint: disable=broad-exception-caught,use-implicit-booleaness-not-comparison

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from ewoa.common.tests.factories import PeriodoFactory
from ewoa.common.utils.meses_utils import nombre_mes_corto
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoPagoChoices
from ewoa.inventory.services.dashboard_service import DashboardService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    GrupoFactory,
    ProductoFactory,
    ProductoPrecioFactory,
    SaldoProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.constants import CONFIG_USA_PROCESO_DIARIO
from ewoa.pos.models.control_diario import PosControlDiario

# =============================================================================
# HELPERS
# =============================================================================


def _crear_tipo_factura_venta(**kwargs):
    """
    Crea un TipoDocumento de clase Factura Venta (clase_documento=1).
    """
    defaults = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "activo": True,
    }
    defaults.update(kwargs)
    return TipoDocumentoFactory(**defaults)


def _crear_documento_venta(tipo_doc, fecha, total, anulado=False, **kwargs):
    """
    Crea un Documento de venta con fecha y total específicos.
    """
    defaults = {"estado_pago": EstadoPagoChoices.PAGADO}
    defaults.update(kwargs)
    return DocumentoFactory(
        tipo_de_documento=tipo_doc,
        fecha=fecha,
        tot_gran_total=Decimal(str(total)),
        anulado=anulado,
        **defaults,
    )


def _crear_item_venta(documento, producto, bodega, cantidad, total, **kwargs):
    """
    Crea un DocumentoItem vinculado a un documento de venta.
    """
    return DocumentoItemFactory(
        documento=documento,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal(str(cantidad)),
        tot_gran_total=Decimal(str(total)),
        **kwargs,
    )


def _crear_saldo_producto(producto, bodega, anio, mes, saldo, costo, costo_ultimo=None):
    """
    Crea un registro de SaldoProducto usando la factory.
    """
    saldo_dec = Decimal(str(saldo))
    if costo_ultimo is not None:
        producto.costo_ultimo = Decimal(str(costo_ultimo))
        producto.save(update_fields=["costo_ultimo"])
    elif not producto.costo_ultimo and saldo_dec > 0:
        producto.costo_ultimo = Decimal(str(costo)) / saldo_dec
        producto.save(update_fields=["costo_ultimo"])

    return SaldoProductoFactory(
        producto=producto,
        bodega=bodega,
        anio=anio,
        mes=mes,
        saldo_total=saldo_dec,
        costo_total=Decimal(str(costo)),
        ultimo_costo=Decimal("0"),
    )


def _crear_unidad_medida(codigo, descripcion, activo=True):
    """
    Crea unidad de medida con uuid (NOT NULL) usable como FK de Producto.
    """
    from ewoa.core.models.unidad_medida import UnidadDeMedida

    return UnidadDeMedida.objects.create(
        codigo=codigo,
        descripcion=descripcion,
        activo=activo,
    )


def _crear_producto_sin_unidad(**kwargs):
    """
    Producto sin unidad de medida; evita lookup ORM de UnidadDeMedida.
    """
    defaults = {
        "unidad_medida": None,
        "grupo": None,
        "subgrupo": None,
        "tipo_inventario": None,
        "tarifa_inc": None,
        "tarifa_ibua": None,
    }
    defaults.update(kwargs)
    return ProductoFactory(**defaults)


# =============================================================================
# PRUEBAS: _obtener_tipos_venta
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerTiposVenta:
    """
    Pruebas para el método interno _obtener_tipos_venta.
    """

    def test_retorna_solo_facturas_venta_activas(self):
        """
        Solo retorna tipos con clase_documento=1 y activo=True.
        """
        fv = _crear_tipo_factura_venta()
        # Tipo con otra clase (factura compra)
        TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            activo=True,
        )
        # Tipo factura venta pero inactivo
        TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            activo=False,
        )

        ids = list(DashboardService._obtener_tipos_venta())
        assert fv.id in ids
        assert len(ids) == 1

    def test_retorna_vacio_sin_tipos_venta(self):
        """
        Retorna queryset vacío si no hay tipos de factura venta.
        """
        ids = list(DashboardService._obtener_tipos_venta())
        assert ids == []

    def test_retorna_multiples_tipos_venta(self):
        """
        Retorna múltiples tipos si hay varias facturas de venta activas.
        """
        fv1 = _crear_tipo_factura_venta()
        fv2 = _crear_tipo_factura_venta()

        ids = list(DashboardService._obtener_tipos_venta())
        assert fv1.id in ids
        assert fv2.id in ids
        assert len(ids) == 2


# =============================================================================
# PRUEBAS: obtener_ventas_kpi
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerVentasKpi:
    """
    Pruebas para obtener_ventas_kpi (hoy, mes, año).
    """

    @pytest.fixture(autouse=True)
    def _aislar_proceso_diario_y_turnos_abiertos(self):
        ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_USA_PROCESO_DIARIO
        ).delete()
        PosControlDiario.objects.filter(esta_aperturado=True).update(
            esta_aperturado=False
        )

    def test_sin_datos_retorna_ceros(self):
        """
        Sin documentos de venta, todos los KPIs son 0.
        """
        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado == {"hoy": 0.0, "mes": 0.0, "anio": 0.0}

    def test_venta_hoy_se_refleja_en_tres_kpis(self):
        """
        Una venta de hoy suma en hoy, mes y año.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 1000)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 1000.0
        assert resultado["mes"] == 1000.0
        assert resultado["anio"] == 1000.0

    def test_proceso_diario_hoy_usa_turno_abierto_no_calendario(self):
        """
        Con proceso diario, «hoy» sigue el día aperturado, no la fecha calendario.
        """
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        tipo_fv = _crear_tipo_factura_venta()
        calendario = timezone.localdate()
        dia_turno = calendario - timedelta(days=1)
        bodega = BodegaFactory(prefijo="KPI")
        PosControlDiario.objects.create(
            fecha=dia_turno,
            bodega=bodega,
            esta_aperturado=True,
            base_inicial=Decimal("0"),
        )
        _crear_documento_venta(
            tipo_fv,
            calendario,
            9000,
            prefijo=bodega.prefijo,
            fecha_cierre=dia_turno,
        )
        _crear_documento_venta(tipo_fv, calendario, 1111)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 9000.0
        assert resultado["mes"] >= 10111.0

    def test_proceso_diario_sin_turno_abierto_usa_fecha_colombia(self):
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 5000)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 5000.0
        assert resultado["mes"] == 5000.0

    def test_venta_ayer_no_aparece_en_hoy(self):
        """
        Una venta de ayer NO aparece en 'hoy', pero sí en mes y año.
        """
        tipo_fv = _crear_tipo_factura_venta()
        ayer = timezone.localdate() - timedelta(days=1)
        hoy = timezone.localdate()

        # Solo si ayer está en el mismo mes
        if ayer.month == hoy.month and ayer.year == hoy.year:
            _crear_documento_venta(tipo_fv, ayer, 500)

            resultado = DashboardService.obtener_ventas_kpi()

            assert resultado["hoy"] == 0.0
            assert resultado["mes"] == 500.0
            assert resultado["anio"] == 500.0

    def test_documentos_anulados_no_se_cuentan(self):
        """
        Los documentos anulados no se incluyen en los KPIs.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 2000, anulado=True)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 0.0
        assert resultado["mes"] == 0.0
        assert resultado["anio"] == 0.0

    def test_documentos_sin_pagar_no_se_cuentan(self):
        """
        Solo suma facturas con estado de pago PAGADO.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(
            tipo_fv, hoy, 5000, estado_pago=EstadoPagoChoices.SIN_PAGAR
        )
        _crear_documento_venta(tipo_fv, hoy, 1000, estado_pago=EstadoPagoChoices.PAGADO)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 1000.0
        assert resultado["mes"] == 1000.0
        assert resultado["anio"] == 1000.0

    def test_suma_multiples_documentos_mismo_dia(self):
        """
        Suma correctamente múltiples documentos del mismo día.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 1000)
        _crear_documento_venta(tipo_fv, hoy, 2500)
        _crear_documento_venta(tipo_fv, hoy, 500)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 4000.0
        assert resultado["mes"] == 4000.0
        assert resultado["anio"] == 4000.0

    def test_no_incluye_otros_tipos_documento(self):
        """
        Solo cuenta facturas de venta, no otros tipos de documento.
        """
        tipo_fv = _crear_tipo_factura_venta()
        tipo_compra = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            activo=True,
        )
        hoy = timezone.localdate()

        _crear_documento_venta(tipo_fv, hoy, 1000)
        _crear_documento_venta(tipo_compra, hoy, 9999)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 1000.0

    def test_resta_notas_credito_del_mismo_dia(self):
        """
        Las NC de venta no anuladas se restan de las ventas netas del KPI.
        """
        tipo_fv = _crear_tipo_factura_venta()
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            activo=True,
        )
        hoy = timezone.localdate()

        _crear_documento_venta(tipo_fv, hoy, 135700)
        _crear_documento_venta(tipo_nc, hoy, 35700)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 100000.0
        assert resultado["mes"] == 100000.0
        assert resultado["anio"] == 100000.0

    def test_nc_anulada_no_se_resta(self):
        """
        Una NC anulada no afecta el KPI de ventas.
        """
        tipo_fv = _crear_tipo_factura_venta()
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            activo=True,
        )
        hoy = timezone.localdate()

        _crear_documento_venta(tipo_fv, hoy, 135700)
        _crear_documento_venta(tipo_nc, hoy, 35700, anulado=True)

        resultado = DashboardService.obtener_ventas_kpi()

        assert resultado["hoy"] == 135700.0

    def test_tipos_de_datos_respuesta(self):
        """
        Los valores son float.
        """
        resultado = DashboardService.obtener_ventas_kpi()

        assert isinstance(resultado["hoy"], float)
        assert isinstance(resultado["mes"], float)
        assert isinstance(resultado["anio"], float)

    def test_estructura_respuesta(self):
        """
        La respuesta tiene exactamente las claves esperadas.
        """
        resultado = DashboardService.obtener_ventas_kpi()

        assert set(resultado.keys()) == {"hoy", "mes", "anio"}


# =============================================================================
# PRUEBAS: obtener_inventario_kpi
# =============================================================================


def _fecha_fin_mes(anio: int, mes: int) -> date:
    from calendar import monthrange

    return date(anio, mes, monthrange(anio, mes)[1])


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerInventarioKpi:
    """
    Pruebas para obtener_inventario_kpi.
    """

    def test_sin_datos_retorna_ceros(self):
        """
        Sin períodos ni saldos, retorna ceros (excepto productos_activos).
        """
        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["valor_total"] == 0.0
        assert resultado["stock_total"] == 0.0
        assert resultado["productos_activos"] == 0

    def test_cuenta_productos_activos(self):
        """
        Cuenta correctamente los productos activos.
        """
        ProductoFactory(activo=True)
        ProductoFactory(activo=True)
        ProductoFactory(activo=False)

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["productos_activos"] == 2

    def test_calcula_totales_ultimo_periodo(self, monkeypatch):
        """
        Calcula valor_total y stock_total con saldo a fecha (cierre de mes).
        """
        producto = ProductoFactory(activo=True)
        bodega = BodegaFactory()

        PeriodoFactory(anio=2026, mes=1)
        _crear_saldo_producto(producto, bodega, 2026, 1, saldo=100, costo=50000)

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: _fecha_fin_mes(2026, 1),
        )

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["stock_total"] == 100.0
        assert resultado["valor_total"] == 50000.0
        assert resultado["costo_total"] == 50000.0
        assert resultado["venta_potencial"] == 0.0
        assert resultado["margen"] == 0.0
        assert resultado["productos_activos"] == 1

    def test_calcula_venta_potencial_y_margen_con_precio_lista(self, monkeypatch):
        """Venta potencial = cantidad × precio lista; margen sobre totales."""
        producto = ProductoFactory(activo=True)
        bodega = BodegaFactory()
        ProductoPrecioFactory(
            producto=producto, numero_precio=1, precio=Decimal("200"), activo=True
        )

        PeriodoFactory(anio=2026, mes=1)
        _crear_saldo_producto(producto, bodega, 2026, 1, saldo=10, costo=1000)

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: _fecha_fin_mes(2026, 1),
        )

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["costo_total"] == 1000.0
        assert resultado["venta_potencial"] == 2000.0
        assert resultado["margen"] == 50.0

    def test_costo_total_usa_costo_ultimo_producto(self, monkeypatch):
        """
        El costo total del KPI usa saldo × costo_ultimo, no SaldoProducto.costo_total.
        """
        producto = ProductoFactory(activo=True, costo_ultimo=Decimal("100"))
        bodega = BodegaFactory()

        PeriodoFactory(anio=2026, mes=1)
        _crear_saldo_producto(
            producto, bodega, 2026, 1, saldo=10, costo=9999, costo_ultimo=Decimal("100")
        )

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: _fecha_fin_mes(2026, 1),
        )

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["costo_total"] == 1000.0
        assert resultado["venta_potencial"] == 0.0

    def test_usa_ultimo_periodo_no_el_primero(self, monkeypatch):
        """
        Usa el saldo vigente a la fecha, no un período antiguo.
        """
        producto = ProductoFactory(activo=True)
        bodega = BodegaFactory()

        PeriodoFactory(anio=2025, mes=6)
        PeriodoFactory(anio=2026, mes=2)

        _crear_saldo_producto(producto, bodega, 2025, 6, saldo=10, costo=1000)
        _crear_saldo_producto(
            producto, bodega, 2026, 2, saldo=200, costo=80000, costo_ultimo=400
        )

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: _fecha_fin_mes(2026, 2),
        )

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["stock_total"] == 200.0
        assert resultado["valor_total"] == 80000.0

    def test_suma_multiples_saldos_mismo_periodo(self, monkeypatch):
        """
        Suma saldos de múltiples productos/bodegas en el mismo período.
        """
        prod1 = ProductoFactory(activo=True)
        prod2 = ProductoFactory(activo=True)
        bodega = BodegaFactory()

        PeriodoFactory(anio=2026, mes=1)

        _crear_saldo_producto(prod1, bodega, 2026, 1, saldo=50, costo=10000)
        _crear_saldo_producto(prod2, bodega, 2026, 1, saldo=30, costo=15000)

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: _fecha_fin_mes(2026, 1),
        )

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["stock_total"] == 80.0
        assert resultado["valor_total"] == 25000.0

    def test_ignora_saldos_negativos_en_stock_disponible(self, monkeypatch):
        """
        Unidades disponibles solo suman saldos positivos.
        """
        prod_pos = ProductoFactory(activo=True)
        prod_neg = ProductoFactory(activo=True)
        bodega = BodegaFactory()

        PeriodoFactory(anio=2026, mes=8)
        _crear_saldo_producto(prod_pos, bodega, 2026, 8, saldo=10, costo=1000)
        _crear_saldo_producto(prod_neg, bodega, 2026, 8, saldo=-40, costo=0)

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: _fecha_fin_mes(2026, 8),
        )

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["stock_total"] == 10.0

    def test_saldo_intramensual_usa_base_mes_anterior(self, monkeypatch):
        """
        A mitad de mes aplica movimientos sobre el saldo del mes anterior.
        """
        producto = ProductoFactory(activo=True, costo_ultimo=Decimal("5"))
        bodega = BodegaFactory()
        tipo_entrada = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
            activo=True,
        )

        PeriodoFactory(anio=2026, mes=7)
        PeriodoFactory(anio=2026, mes=8)
        _crear_saldo_producto(producto, bodega, 2026, 7, saldo=10, costo=50)

        doc = DocumentoFactory(
            tipo_de_documento=tipo_entrada,
            fecha=date(2026, 8, 10),
            anulado=False,
        )
        DocumentoItemFactory(
            documento=doc,
            producto=producto,
            bodega=bodega,
            cantidad=Decimal("2"),
            costo_total=Decimal("10"),
        )

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: date(2026, 8, 15),
        )

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["stock_total"] == 12.0

    def test_sin_periodo_retorna_ceros_con_productos(self):
        """
        Sin períodos pero con productos activos, valor/stock son 0.
        """
        ProductoFactory(activo=True)

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["valor_total"] == 0.0
        assert resultado["stock_total"] == 0.0
        assert resultado["productos_activos"] == 1

    def test_estructura_respuesta(self):
        """
        La respuesta tiene las claves esperadas.
        """
        resultado = DashboardService.obtener_inventario_kpi()

        assert set(resultado.keys()) == {
            "valor_total",
            "costo_total",
            "stock_total",
            "venta_potencial",
            "margen",
            "productos_activos",
            "stock_por_unidad",
        }

    def test_stock_por_unidad_sin_saldos_lista_unidades_activas_en_cero(self):
        """
        Sin saldos, stock_por_unidad incluye unidades activas con cantidad 0.
        """
        unidad = _crear_unidad_medida("UN", "Unidades", activo=True)
        _crear_unidad_medida("KG", "Kilogramos", activo=True)
        _crear_unidad_medida("OFF", "Inactiva", activo=False)

        resultado = DashboardService.obtener_inventario_kpi()

        assert isinstance(resultado["stock_por_unidad"], list)
        ids = [fila["unidad_medida_id"] for fila in resultado["stock_por_unidad"]]
        assert unidad.id in ids
        assert all(fila["cantidad"] == 0.0 for fila in resultado["stock_por_unidad"])
        assert resultado["stock_por_unidad"][-1]["unidad_medida_id"] is None
        assert (
            resultado["stock_por_unidad"][-1]["descripcion"] == "Sin unidad de medida"
        )

    def test_stock_por_unidad_agrupa_y_suma_coherente(self, monkeypatch):
        """
        Agrupa saldos positivos por unidad; la suma coincide con stock_total.
        """
        un_caja = _crear_unidad_medida("CJ", "Cajas", activo=True)
        un_unidad = _crear_unidad_medida("UN2", "Unidades", activo=True)
        bodega = BodegaFactory()
        PeriodoFactory(anio=2026, mes=1)

        prod_caja = ProductoFactory(activo=True, unidad_medida=un_caja)
        prod_unidad = ProductoFactory(activo=True, unidad_medida=un_unidad)
        prod_sin = _crear_producto_sin_unidad(activo=True)

        _crear_saldo_producto(prod_caja, bodega, 2026, 1, saldo=10, costo=0)
        _crear_saldo_producto(prod_unidad, bodega, 2026, 1, saldo=-25, costo=0)
        _crear_saldo_producto(prod_sin, bodega, 2026, 1, saldo=3, costo=0)

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: _fecha_fin_mes(2026, 1),
        )

        resultado = DashboardService.obtener_inventario_kpi()

        assert resultado["stock_total"] == 13.0
        por_id = {
            f["unidad_medida_id"]: f["cantidad"] for f in resultado["stock_por_unidad"]
        }
        assert por_id[un_caja.id] == 10.0
        assert por_id[un_unidad.id] == 0.0  # saldo negativo no cuenta como disponible
        assert por_id[None] == 3.0
        assert (
            sum(f["cantidad"] for f in resultado["stock_por_unidad"])
            == resultado["stock_total"]
        )

    def test_stock_por_unidad_orden_desc_y_sin_unidad_al_final(self, monkeypatch):
        """
        Ordena unidades por cantidad descendente y deja sin unidad al final.
        """
        un_caja = _crear_unidad_medida("CJ2", "Cajas", activo=True)
        un_par = _crear_unidad_medida("PR", "Pares", activo=True)
        bodega = BodegaFactory()
        PeriodoFactory(anio=2026, mes=1)

        _crear_saldo_producto(
            ProductoFactory(activo=True, unidad_medida=un_caja),
            bodega,
            2026,
            1,
            saldo=10,
            costo=0,
        )
        _crear_saldo_producto(
            ProductoFactory(activo=True, unidad_medida=un_par),
            bodega,
            2026,
            1,
            saldo=8,
            costo=0,
        )

        monkeypatch.setattr(
            "ewoa.inventory.services.dashboard_service.timezone.localdate",
            lambda: _fecha_fin_mes(2026, 1),
        )

        filas = DashboardService.obtener_inventario_kpi()["stock_por_unidad"]
        cantidades = [f["cantidad"] for f in filas[:-1]]
        assert cantidades == sorted(cantidades, reverse=True)
        assert filas[-1]["unidad_medida_id"] is None


# =============================================================================
# PRUEBAS: obtener_ventas_semana
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerVentasSemana:
    """
    Pruebas para obtener_ventas_semana.
    """

    def test_retorna_siete_dias(self):
        """
        Siempre retorna exactamente 7 elementos.
        """
        resultado = DashboardService.obtener_ventas_semana()

        assert len(resultado) == 7

    def test_sin_datos_retorna_siete_dias_con_ceros(self):
        """
        Sin ventas, retorna 7 días con total=0.
        """
        resultado = DashboardService.obtener_ventas_semana()

        for dia in resultado:
            assert dia["total"] == 0.0

    def test_estructura_de_cada_dia(self):
        """
        Cada elemento tiene fecha, dia y total.
        """
        resultado = DashboardService.obtener_ventas_semana()

        for dia in resultado:
            assert "fecha" in dia
            assert "dia" in dia
            assert "total" in dia

    def test_ventas_hoy_aparecen(self):
        """
        Una venta de hoy aparece en el último día del resultado.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 3000)

        resultado = DashboardService.obtener_ventas_semana()

        ultimo_dia = resultado[-1]
        assert ultimo_dia["fecha"] == hoy.isoformat()
        assert ultimo_dia["total"] == 3000.0

    def test_dias_sin_ventas_tienen_cero(self):
        """
        Días sin ventas tienen total=0, no se omiten.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 1000)

        resultado = DashboardService.obtener_ventas_semana()

        dias_sin_ventas = [d for d in resultado if d["fecha"] != hoy.isoformat()]
        for dia in dias_sin_ventas:
            assert dia["total"] == 0.0

    def test_orden_cronologico(self):
        """
        Los días están ordenados del más antiguo al más reciente.
        """
        resultado = DashboardService.obtener_ventas_semana()

        fechas = [d["fecha"] for d in resultado]
        assert fechas == sorted(fechas)

    def test_no_incluye_documentos_anulados(self):
        """
        No incluye documentos anulados en la semana.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 5000, anulado=True)

        resultado = DashboardService.obtener_ventas_semana()

        ultimo_dia = resultado[-1]
        assert ultimo_dia["total"] == 0.0

    def test_rango_correcto_de_fechas(self):
        """
        El rango es exactamente de hace 6 días hasta hoy (7 días).
        """
        hoy = timezone.localdate()
        hace_6 = hoy - timedelta(days=6)

        resultado = DashboardService.obtener_ventas_semana()

        assert resultado[0]["fecha"] == hace_6.isoformat()
        assert resultado[-1]["fecha"] == hoy.isoformat()


# =============================================================================
# PRUEBAS: obtener_ventas_mensuales
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerVentasMensuales:
    """
    Pruebas para obtener_ventas_mensuales.
    """

    def test_sin_datos_retorna_lista_vacia(self):
        """
        Sin documentos de venta, retorna lista vacía.
        """
        resultado = DashboardService.obtener_ventas_mensuales()

        assert resultado == []

    def test_agrupa_por_mes(self):
        """
        Agrupa ventas por mes correctamente.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        primer_dia_mes = hoy.replace(day=1)

        _crear_documento_venta(tipo_fv, primer_dia_mes, 1000)
        _crear_documento_venta(tipo_fv, primer_dia_mes + timedelta(days=1), 2000)

        resultado = DashboardService.obtener_ventas_mensuales()

        assert len(resultado) >= 1
        # El mes actual debe tener la suma
        mes_actual = [
            r
            for r in resultado
            if r["mes_numero"] == hoy.month and r["anio"] == hoy.year
        ]
        assert len(mes_actual) == 1
        assert mes_actual[0]["total"] == 3000.0

    def test_estructura_de_cada_mes(self):
        """
        Cada elemento tiene la estructura correcta.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 100)

        resultado = DashboardService.obtener_ventas_mensuales()

        for mes in resultado:
            assert "mes" in mes
            assert "mes_numero" in mes
            assert "anio" in mes
            assert "total" in mes
            assert "fecha" in mes
            assert isinstance(mes["total"], float)

    def test_nombre_mes_correcto(self):
        """
        El nombre del mes corresponde al número.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 100)

        resultado = DashboardService.obtener_ventas_mensuales()

        for mes in resultado:
            nombre_esperado = nombre_mes_corto(mes["mes_numero"])
            assert mes["mes"] == nombre_esperado

    def test_respeta_parametro_meses(self):
        """
        El resultado no excede el número de meses solicitado.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()

        # Crear ventas en varios meses
        for i in range(5):
            fecha = hoy.replace(day=1) - timedelta(days=30 * i)
            try:
                _crear_documento_venta(tipo_fv, fecha, 100 * (i + 1))
            except Exception:
                pass

        resultado = DashboardService.obtener_ventas_mensuales(meses=3)

        assert len(resultado) <= 3

    def test_orden_cronologico(self):
        """
        Los meses están en orden cronológico ascendente.
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 100)

        resultado = DashboardService.obtener_ventas_mensuales()

        for i in range(len(resultado) - 1):
            actual = (resultado[i]["anio"], resultado[i]["mes_numero"])
            siguiente = (resultado[i + 1]["anio"], resultado[i + 1]["mes_numero"])
            assert actual <= siguiente


# =============================================================================
# PRUEBAS: obtener_tendencia_ventas_general
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerTendenciaVentasGeneral:
    """
    Pruebas para obtener_tendencia_ventas_general.
    """

    def test_sin_datos_retorna_ceros(self):
        """
        Sin ventas retorna totales en 0 y variación en 0.
        """
        resultado = DashboardService.obtener_tendencia_ventas_general(mes=1, anio=2026)

        assert resultado["total_actual"] == 0
        assert resultado["total_anterior"] == 0
        assert resultado["variacion_porcentual"] == 0.0

    def test_estructura_respuesta(self):
        """
        La respuesta tiene las claves esperadas.
        """
        resultado = DashboardService.obtener_tendencia_ventas_general()

        assert set(resultado.keys()) == {
            "total_actual",
            "total_anterior",
            "variacion_porcentual",
        }

    def test_variacion_positiva(self):
        """
        Calcula variación positiva correctamente.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        producto = ProductoFactory()
        hoy = timezone.localdate()
        mes_actual = hoy.month
        anio_actual = hoy.year

        # Ventas mes actual
        doc_actual = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 1000)
        _crear_item_venta(doc_actual, producto, bodega, cantidad=100, total=1000)

        # Ventas mes anterior
        if mes_actual == 1:
            mes_ant = 12
            anio_ant = anio_actual - 1
        else:
            mes_ant = mes_actual - 1
            anio_ant = anio_actual

        fecha_anterior = date(anio_ant, mes_ant, 15)
        doc_anterior = _crear_documento_venta(tipo_fv, fecha_anterior, 500)
        _crear_item_venta(doc_anterior, producto, bodega, cantidad=50, total=500)

        resultado = DashboardService.obtener_tendencia_ventas_general(
            mes=mes_actual, anio=anio_actual
        )

        assert resultado["total_actual"] == 100.0
        assert resultado["total_anterior"] == 50.0
        assert resultado["variacion_porcentual"] == 100.0  # (100-50)/50*100

    def test_variacion_cuando_anterior_es_cero(self):
        """
        Cuando el mes anterior es 0, la variación es 100% si hay ventas actuales.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        producto = ProductoFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 1000)
        _crear_item_venta(doc, producto, bodega, cantidad=50, total=1000)

        resultado = DashboardService.obtener_tendencia_ventas_general(
            mes=hoy.month, anio=hoy.year
        )

        assert resultado["total_actual"] == 50.0
        assert resultado["variacion_porcentual"] == 100.0

    def test_primer_mes_disponible_no_calcula_anterior(self):
        """
        Para enero 2024 (primer mes), no calcula mes anterior.
        """
        resultado = DashboardService.obtener_tendencia_ventas_general(mes=1, anio=2024)

        assert resultado["total_anterior"] == 0


# =============================================================================
# PRUEBAS: obtener_productos_mas_vendidos
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerProductosMasVendidos:
    """
    Pruebas para obtener_productos_mas_vendidos.
    """

    def test_sin_datos_retorna_lista_vacia(self):
        """
        Sin ventas, retorna lista vacía.
        """
        resultado = DashboardService.obtener_productos_mas_vendidos()

        assert resultado == []

    def test_retorna_productos_vendidos(self):
        """
        Retorna productos con ventas en el período.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        producto = ProductoFactory(descripcion="Producto Estrella")
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 5000)
        _crear_item_venta(doc, producto, bodega, cantidad=25, total=5000)

        resultado = DashboardService.obtener_productos_mas_vendidos(
            mes=hoy.month, anio=hoy.year
        )

        assert len(resultado) == 1
        assert resultado[0]["producto_nombre"] == "Producto Estrella"
        assert resultado[0]["cantidad_vendida"] == 25.0
        assert resultado[0]["valor_total"] == 5000.0

    def test_respeta_limite(self):
        """
        No retorna más productos del límite solicitado.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        hoy = timezone.localdate()

        for i in range(10):
            producto = ProductoFactory()
            doc = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 100 * (i + 1))
            _crear_item_venta(
                doc, producto, bodega, cantidad=i + 1, total=100 * (i + 1)
            )

        resultado = DashboardService.obtener_productos_mas_vendidos(
            limite=5, mes=hoy.month, anio=hoy.year
        )

        assert len(resultado) <= 5

    def test_ordenado_por_cantidad_descendente(self):
        """
        Los productos están ordenados de mayor a menor cantidad vendida.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        hoy = timezone.localdate()

        for cant in [10, 50, 30, 5, 80]:
            producto = ProductoFactory()
            doc = _crear_documento_venta(tipo_fv, hoy.replace(day=1), cant * 100)
            _crear_item_venta(doc, producto, bodega, cantidad=cant, total=cant * 100)

        resultado = DashboardService.obtener_productos_mas_vendidos(
            mes=hoy.month, anio=hoy.year
        )

        cantidades = [r["cantidad_vendida"] for r in resultado]
        assert cantidades == sorted(cantidades, reverse=True)

    def test_estructura_de_cada_producto(self):
        """
        Cada producto tiene las claves esperadas.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        producto = ProductoFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 1000)
        _crear_item_venta(doc, producto, bodega, cantidad=10, total=1000)

        resultado = DashboardService.obtener_productos_mas_vendidos(
            mes=hoy.month, anio=hoy.year
        )

        claves_esperadas = {
            "producto_id",
            "producto_nombre",
            "categoria",
            "cantidad_vendida",
            "cantidad_vendida_anterior",
            "variacion_porcentual",
            "valor_total",
        }
        assert set(resultado[0].keys()) == claves_esperadas

    def test_calcula_variacion_con_mes_anterior(self):
        """
        Calcula variación porcentual con respecto al mes anterior.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        producto = ProductoFactory()
        hoy = timezone.localdate()

        # Venta mes actual
        doc_actual = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 2000)
        _crear_item_venta(doc_actual, producto, bodega, cantidad=20, total=2000)

        # Venta mes anterior
        mes_actual = hoy.month
        anio_actual = hoy.year
        if mes_actual == 1:
            mes_ant, anio_ant = 12, anio_actual - 1
        else:
            mes_ant, anio_ant = mes_actual - 1, anio_actual

        fecha_anterior = date(anio_ant, mes_ant, 15)
        doc_anterior = _crear_documento_venta(tipo_fv, fecha_anterior, 1000)
        _crear_item_venta(doc_anterior, producto, bodega, cantidad=10, total=1000)

        resultado = DashboardService.obtener_productos_mas_vendidos(
            mes=mes_actual, anio=anio_actual
        )

        assert len(resultado) == 1
        assert resultado[0]["cantidad_vendida"] == 20.0
        assert resultado[0]["cantidad_vendida_anterior"] == 10.0
        assert resultado[0]["variacion_porcentual"] == 100.0  # (20-10)/10*100

    def test_sin_ventas_anterior_variacion_100(self):
        """
        Si no hay ventas anteriores, la variación es 100%.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        producto = ProductoFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 500)
        _crear_item_venta(doc, producto, bodega, cantidad=5, total=500)

        resultado = DashboardService.obtener_productos_mas_vendidos(
            mes=hoy.month, anio=hoy.year
        )

        assert resultado[0]["variacion_porcentual"] == 100.0

    def test_categoria_sin_grupo_muestra_sin_categoria(self):
        """
        Si el producto no tiene grupo, la categoría es 'Sin categoría'.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        producto = ProductoFactory(grupo=None, subgrupo=None)
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 100)
        _crear_item_venta(doc, producto, bodega, cantidad=1, total=100)

        resultado = DashboardService.obtener_productos_mas_vendidos(
            mes=hoy.month, anio=hoy.year
        )

        assert resultado[0]["categoria"] == "Sin categoría"

    def test_no_incluye_documentos_anulados(self):
        """
        No cuenta ventas de documentos anulados.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        producto = ProductoFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy.replace(day=1), 100, anulado=True)
        _crear_item_venta(doc, producto, bodega, cantidad=10, total=100)

        resultado = DashboardService.obtener_productos_mas_vendidos(
            mes=hoy.month, anio=hoy.year
        )

        assert resultado == []


# =============================================================================
# PRUEBAS: obtener_categorias_inventario
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerCategoriasInventario:
    """
    Pruebas para obtener_categorias_inventario.
    """

    def test_sin_datos_retorna_lista_vacia(self):
        """
        Sin ventas retorna lista vacía.
        """
        resultado = DashboardService.obtener_categorias_inventario()

        assert resultado == []

    def test_retorna_categorias_con_ventas(self):
        """
        Retorna categorías que tienen ventas asociadas.
        """
        tipo_fv = _crear_tipo_factura_venta()
        grupo = GrupoFactory(descripcion="Bebidas")
        producto = ProductoFactory(grupo=grupo, activo=True)
        bodega = BodegaFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy, 5000)
        _crear_item_venta(doc, producto, bodega, cantidad=10, total=5000)

        resultado = DashboardService.obtener_categorias_inventario()

        assert len(resultado) >= 1
        bebidas = [c for c in resultado if c["nombre"] == "Bebidas"]
        assert len(bebidas) == 1
        assert bebidas[0]["valor"] == 5000.0

    def test_estructura_de_cada_categoria(self):
        """
        Cada categoría tiene las claves correctas.
        """
        tipo_fv = _crear_tipo_factura_venta()
        grupo = GrupoFactory()
        producto = ProductoFactory(grupo=grupo, activo=True)
        bodega = BodegaFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy, 100)
        _crear_item_venta(doc, producto, bodega, cantidad=1, total=100)

        resultado = DashboardService.obtener_categorias_inventario()

        for cat in resultado:
            assert "nombre" in cat
            assert "valor" in cat
            assert "productos_count" in cat
            assert isinstance(cat["valor"], float)
            assert isinstance(cat["productos_count"], int)

    def test_cuenta_productos_activos_por_grupo(self):
        """
        Cuenta correctamente los productos activos de cada grupo.
        """
        tipo_fv = _crear_tipo_factura_venta()
        grupo = GrupoFactory(descripcion="Electrónica")
        prod1 = ProductoFactory(grupo=grupo, activo=True)
        ProductoFactory(grupo=grupo, activo=True)
        ProductoFactory(grupo=grupo, activo=False)  # Inactivo, no cuenta
        bodega = BodegaFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy, 100)
        _crear_item_venta(doc, prod1, bodega, cantidad=1, total=100)

        resultado = DashboardService.obtener_categorias_inventario()

        electronica = [c for c in resultado if c["nombre"] == "Electrónica"]
        assert len(electronica) == 1
        assert electronica[0]["productos_count"] == 2

    def test_respeta_limite(self):
        """
        Respeta el parámetro límite.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        hoy = timezone.localdate()

        for i in range(5):
            grupo = GrupoFactory()
            producto = ProductoFactory(grupo=grupo, activo=True)
            doc = _crear_documento_venta(tipo_fv, hoy, 100 * (i + 1))
            _crear_item_venta(doc, producto, bodega, cantidad=1, total=100 * (i + 1))

        resultado = DashboardService.obtener_categorias_inventario(limite=3)

        assert len(resultado) <= 3

    def test_sin_limite_retorna_todas(self):
        """
        Sin límite retorna todas las categorías.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        hoy = timezone.localdate()

        grupos_creados = 0
        for _ in range(4):
            grupo = GrupoFactory()
            producto = ProductoFactory(grupo=grupo, activo=True)
            doc = _crear_documento_venta(tipo_fv, hoy, 100)
            _crear_item_venta(doc, producto, bodega, cantidad=1, total=100)
            grupos_creados += 1

        resultado = DashboardService.obtener_categorias_inventario(limite=None)

        assert len(resultado) >= grupos_creados

    def test_ordenadas_por_valor_descendente(self):
        """
        Las categorías están ordenadas de mayor a menor valor.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory()
        hoy = timezone.localdate()

        for valor in [100, 500, 300]:
            grupo = GrupoFactory()
            producto = ProductoFactory(grupo=grupo, activo=True)
            doc = _crear_documento_venta(tipo_fv, hoy, valor)
            _crear_item_venta(doc, producto, bodega, cantidad=1, total=valor)

        resultado = DashboardService.obtener_categorias_inventario()

        valores = [c["valor"] for c in resultado]
        assert valores == sorted(valores, reverse=True)


# =============================================================================
# PRUEBAS: obtener_bodegas_top_ventas
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerBodegasTopVentas:
    """
    Pruebas para obtener_bodegas_top_ventas.
    """

    def test_sin_datos_retorna_estructura_vacia(self):
        """
        Sin datos retorna lista vacía de bodegas y total=0.
        """
        resultado = DashboardService.obtener_bodegas_top_ventas()

        assert resultado["bodegas"] == []
        assert resultado["total_bodegas"] == 0

    def test_estructura_respuesta(self):
        """
        La respuesta tiene bodegas y total_bodegas.
        """
        resultado = DashboardService.obtener_bodegas_top_ventas()

        assert "bodegas" in resultado
        assert "total_bodegas" in resultado
        assert isinstance(resultado["bodegas"], list)
        assert isinstance(resultado["total_bodegas"], int)

    def test_retorna_bodegas_con_ventas(self):
        """
        Retorna bodegas que tienen ventas.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory(descripcion="Bodega Principal", activo=True)
        producto = ProductoFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy, 8000)
        _crear_item_venta(doc, producto, bodega, cantidad=10, total=8000)

        resultado = DashboardService.obtener_bodegas_top_ventas()

        assert len(resultado["bodegas"]) >= 1
        nombres = [b["nombre"] for b in resultado["bodegas"]]
        assert "Bodega Principal" in nombres

    def test_cuenta_total_bodegas_activas(self):
        """
        Cuenta todas las bodegas activas, no solo las que tienen ventas.
        """
        BodegaFactory(activo=True)
        BodegaFactory(activo=True)
        BodegaFactory(activo=False)  # No cuenta

        resultado = DashboardService.obtener_bodegas_top_ventas()

        assert resultado["total_bodegas"] == 2

    def test_estructura_de_cada_bodega(self):
        """
        Cada bodega tiene id, nombre, prefijo, valor_ventas.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy, 100)
        _crear_item_venta(doc, producto, bodega, cantidad=1, total=100)

        resultado = DashboardService.obtener_bodegas_top_ventas()

        for bod in resultado["bodegas"]:
            assert "id" in bod
            assert "nombre" in bod
            assert "prefijo" in bod
            assert "valor_ventas" in bod
            assert isinstance(bod["valor_ventas"], float)

    def test_respeta_limite(self):
        """
        No retorna más bodegas del límite solicitado.
        """
        tipo_fv = _crear_tipo_factura_venta()
        producto = ProductoFactory()
        hoy = timezone.localdate()

        for i in range(5):
            bodega = BodegaFactory(activo=True)
            doc = _crear_documento_venta(tipo_fv, hoy, 100 * (i + 1))
            _crear_item_venta(doc, producto, bodega, cantidad=1, total=100 * (i + 1))

        resultado = DashboardService.obtener_bodegas_top_ventas(limite=3)

        assert len(resultado["bodegas"]) <= 3

    def test_ordenadas_por_ventas_descendente(self):
        """
        Las bodegas están ordenadas de mayor a menor ventas.
        """
        tipo_fv = _crear_tipo_factura_venta()
        producto = ProductoFactory()
        hoy = timezone.localdate()

        for valor in [100, 500, 300]:
            bodega = BodegaFactory(activo=True)
            doc = _crear_documento_venta(tipo_fv, hoy, valor)
            _crear_item_venta(doc, producto, bodega, cantidad=1, total=valor)

        resultado = DashboardService.obtener_bodegas_top_ventas(limite=10)

        valores = [b["valor_ventas"] for b in resultado["bodegas"]]
        assert valores == sorted(valores, reverse=True)

    def test_no_incluye_bodegas_inactivas_en_ventas(self):
        """
        No incluye bodegas inactivas en las ventas (aunque tengan docs).
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega_inactiva = BodegaFactory(activo=False)
        producto = ProductoFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy, 9999)
        _crear_item_venta(doc, producto, bodega_inactiva, cantidad=1, total=9999)

        resultado = DashboardService.obtener_bodegas_top_ventas()

        ids_bodegas = [b["id"] for b in resultado["bodegas"]]
        assert bodega_inactiva.id not in ids_bodegas

    def test_no_incluye_documentos_anulados(self):
        """
        No incluye ventas de documentos anulados.
        """
        tipo_fv = _crear_tipo_factura_venta()
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory()
        hoy = timezone.localdate()

        doc = _crear_documento_venta(tipo_fv, hoy, 5000, anulado=True)
        _crear_item_venta(doc, producto, bodega, cantidad=10, total=5000)

        resultado = DashboardService.obtener_bodegas_top_ventas()

        # La bodega no debería aparecer con ventas
        for bod in resultado["bodegas"]:
            if bod["id"] == bodega.id:
                pytest.fail("La bodega con solo docs anulados no debería aparecer")


# =============================================================================
# PRUEBAS: obtener_balance_facturacion
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestObtenerBalanceFacturacion:
    """
    Balance operativo de facturación en dashboard.
    """

    def test_sin_datos_retorna_ceros(self):
        resultado = DashboardService.obtener_balance_facturacion(periodicidad="mes")

        assert resultado["ventas"] == 0.0
        assert resultado["devoluciones"] == 0.0
        assert resultado["compras"] == 0.0
        assert resultado["gastos"] == 0.0
        assert resultado["balance"] == 0.0
        assert resultado["periodicidad"] == "mes"

    def test_calcula_balance_con_movimientos(self):
        from ewoa.inventory.models.gasto import Gasto
        from ewoa.inventory.models.gasto_documento import GastoDocumento

        tipo_fv = _crear_tipo_factura_venta()
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            activo=True,
        )
        tipo_fc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            activo=True,
        )
        hoy = timezone.localdate()
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory()

        _crear_documento_venta(tipo_fv, hoy, 10_000)
        _crear_documento_venta(tipo_nc, hoy, 1_000)

        doc_compra = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            fecha=hoy,
            anulado=False,
            tot_gran_total=Decimal("0"),
        )
        _crear_item_venta(doc_compra, producto, bodega, cantidad=1, total=3_000)

        gasto_cat = Gasto.objects.create(
            codigo="G-BAL-01",
            nombre="Gasto balance test",
            activo=True,
        )
        GastoDocumento.objects.create(
            documento=doc_compra,
            gasto=gasto_cat,
            valor_base=Decimal("500"),
            valor_iva=Decimal("0"),
            valor_consumo=Decimal("0"),
            valor_total=Decimal("500"),
        )

        resultado = DashboardService.obtener_balance_facturacion(periodicidad="mes")

        assert resultado["ventas"] == 10_000.0
        assert resultado["devoluciones"] == 1_000.0
        assert resultado["compras"] == 3_000.0
        assert resultado["gastos"] == 500.0
        assert resultado["balance"] == 5_500.0

    def test_fv_sin_pagar_suma_en_ventas(self):
        """
        Balance incluye FV no pagadas (a diferencia del KPI pagado).
        """
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(
            tipo_fv,
            hoy,
            4_000,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
        )

        resultado = DashboardService.obtener_balance_facturacion(periodicidad="mes")

        assert resultado["ventas"] == 4_000.0

    def test_documentos_anulados_no_cuentan(self):
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        _crear_documento_venta(tipo_fv, hoy, 9_999, anulado=True)

        resultado = DashboardService.obtener_balance_facturacion(periodicidad="mes")

        assert resultado["ventas"] == 0.0

    def test_filtro_bodega_en_items(self):
        tipo_fv = _crear_tipo_factura_venta()
        hoy = timezone.localdate()
        bodega_a = BodegaFactory(activo=True)
        bodega_b = BodegaFactory(activo=True)
        producto = ProductoFactory()

        doc_a = _crear_documento_venta(tipo_fv, hoy, 100)
        doc_b = _crear_documento_venta(tipo_fv, hoy, 100)
        _crear_item_venta(doc_a, producto, bodega_a, cantidad=1, total=1_000)
        _crear_item_venta(doc_b, producto, bodega_b, cantidad=1, total=5_000)

        resultado = DashboardService.obtener_balance_facturacion(
            periodicidad="mes", bodega_id=bodega_a.id
        )

        assert resultado["ventas"] == 1_000.0

    def test_periodicidad_invalida_lanza_error(self):
        with pytest.raises(ValueError, match="periodicidad"):
            DashboardService.obtener_balance_facturacion(periodicidad="semana")


# =============================================================================
# PRUEBAS: Vista DashboardViewSet (integración)
# =============================================================================


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDashboardViewSet:
    """
    Pruebas de integración para los endpoints del dashboard.
    """

    BASE_URL = "/api/inventario/dashboard"

    @pytest.fixture(autouse=True)
    def setup(self, api_client):
        """
        Configurar cliente API autenticado.
        """
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType

        from ewoa.users.tests.factories import UserFactory

        self.client = api_client
        self.user = UserFactory(is_staff=True, is_superuser=False)
        self.client.force_authenticate(user=self.user)
        ct = ContentType.objects.get(app_label="inventory", model="producto")
        perm = Permission.objects.get(
            content_type=ct,
            codename="view_dashboard_balance_negocio",
        )
        self.user.user_permissions.add(perm)

    # --- Autenticación ---

    def test_endpoints_accesibles_autenticado(self):
        """
        Todos los endpoints responden 200 para usuarios autenticados.
        """
        endpoints = [
            "ventas-kpi",
            "ventas-semana",
            "inventario-kpi",
            "ventas-mensuales",
            "productos-top",
            "categorias-inventario",
            "bodegas-top-ventas",
            "balance-facturacion",
        ]
        for endpoint in endpoints:
            response = self.client.get(f"{self.BASE_URL}/{endpoint}/")
            assert (
                response.status_code == 200
            ), f"Endpoint {endpoint} falló con status {response.status_code}"

    # --- ventas-kpi ---

    def test_ventas_kpi_200(self):
        response = self.client.get(f"{self.BASE_URL}/ventas-kpi/")
        assert response.status_code == 200
        assert set(response.data.keys()) == {"hoy", "mes", "anio"}

    # --- ventas-semana ---

    def test_ventas_semana_200(self):
        response = self.client.get(f"{self.BASE_URL}/ventas-semana/")
        assert response.status_code == 200
        assert len(response.data) == 7

    # --- inventario-kpi ---

    def test_inventario_kpi_200(self):
        response = self.client.get(f"{self.BASE_URL}/inventario-kpi/")
        assert response.status_code == 200
        assert set(response.data.keys()) == {
            "valor_total",
            "costo_total",
            "stock_total",
            "venta_potencial",
            "margen",
            "productos_activos",
            "stock_por_unidad",
            "alerta_inventario",
        }

    # --- ventas-mensuales ---

    def test_ventas_mensuales_200(self):
        response = self.client.get(f"{self.BASE_URL}/ventas-mensuales/")
        assert response.status_code == 200
        assert isinstance(response.data, list)

    def test_ventas_mensuales_parametro_meses(self):
        """
        Acepta parámetro meses válido.
        """
        response = self.client.get(f"{self.BASE_URL}/ventas-mensuales/", {"meses": 6})
        assert response.status_code == 200

    def test_ventas_mensuales_meses_invalido_usa_default(self):
        """
        Un valor inválido de meses usa el default (12).
        """
        response = self.client.get(f"{self.BASE_URL}/ventas-mensuales/", {"meses": 99})
        assert response.status_code == 200

    # --- productos-top ---

    def test_productos_top_200(self):
        response = self.client.get(f"{self.BASE_URL}/productos-top/")
        assert response.status_code == 200
        assert "productos" in response.data
        assert "tendencia_general" in response.data
        assert "periodo" in response.data
        assert "es_primer_mes" in response.data

    def test_productos_top_parametros(self):
        """
        Acepta parámetros límite, mes y año.
        """
        response = self.client.get(
            f"{self.BASE_URL}/productos-top/",
            {"limite": 5, "mes": 1, "anio": 2026},
        )
        assert response.status_code == 200
        assert response.data["periodo"]["mes"] == 1
        assert response.data["periodo"]["anio"] == 2026

    def test_productos_top_limite_invalido_usa_default(self):
        """
        Un límite inválido usa el default (10).
        """
        response = self.client.get(f"{self.BASE_URL}/productos-top/", {"limite": 99})
        assert response.status_code == 200

    def test_productos_top_mes_invalido_usa_actual(self):
        """
        Un mes inválido (>12 o <1) usa el mes actual.
        """
        hoy = timezone.now()
        response = self.client.get(f"{self.BASE_URL}/productos-top/", {"mes": 13})
        assert response.status_code == 200
        assert response.data["periodo"]["mes"] == hoy.month

    def test_productos_top_primer_mes_flag(self):
        """
        Enero 2024 marca es_primer_mes=True.
        """
        response = self.client.get(
            f"{self.BASE_URL}/productos-top/", {"mes": 1, "anio": 2024}
        )
        assert response.status_code == 200
        assert response.data["es_primer_mes"] is True

    # --- categorias-inventario ---

    def test_categorias_inventario_200(self):
        response = self.client.get(f"{self.BASE_URL}/categorias-inventario/")
        assert response.status_code == 200
        assert isinstance(response.data, list)

    def test_categorias_inventario_con_limite(self):
        response = self.client.get(
            f"{self.BASE_URL}/categorias-inventario/", {"limite": 5}
        )
        assert response.status_code == 200

    def test_categorias_inventario_limite_negativo_usa_default(self):
        """
        Un límite negativo se ajusta a 5.
        """
        response = self.client.get(
            f"{self.BASE_URL}/categorias-inventario/", {"limite": -1}
        )
        assert response.status_code == 200

    # --- bodegas-top-ventas ---

    def test_bodegas_top_ventas_200(self):
        response = self.client.get(f"{self.BASE_URL}/bodegas-top-ventas/")
        assert response.status_code == 200
        assert "bodegas" in response.data
        assert "total_bodegas" in response.data

    def test_bodegas_top_ventas_con_limite(self):
        response = self.client.get(
            f"{self.BASE_URL}/bodegas-top-ventas/", {"limite": 3}
        )
        assert response.status_code == 200

    def test_bodegas_top_ventas_limite_invalido_usa_default(self):
        """
        Un límite inválido usa el default (5).
        """
        response = self.client.get(
            f"{self.BASE_URL}/bodegas-top-ventas/", {"limite": 99}
        )
        assert response.status_code == 200

    # --- balance-facturacion ---

    def test_balance_facturacion_200(self):
        response = self.client.get(f"{self.BASE_URL}/balance-facturacion/")
        assert response.status_code == 200
        assert set(response.data.keys()) == {
            "periodicidad",
            "mes",
            "anio",
            "ventas",
            "devoluciones",
            "compras",
            "gastos",
            "balance",
        }

    def test_balance_facturacion_periodicidad_invalida_400(self):
        response = self.client.get(
            f"{self.BASE_URL}/balance-facturacion/",
            {"periodicidad": "semana"},
        )
        assert response.status_code == 400

    def test_balance_facturacion_403_sin_permiso(self):
        from ewoa.users.tests.factories import UserFactory

        user = UserFactory(is_staff=True, is_superuser=False)
        self.client.force_authenticate(user=user)
        response = self.client.get(f"{self.BASE_URL}/balance-facturacion/")
        assert response.status_code == 403
