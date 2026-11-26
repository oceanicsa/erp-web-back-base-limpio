from django.urls import include, path
from rest_framework.routers import DefaultRouter

from ewoa.core.views.unidad_medida import (
    UnidadDeMedidaDianViewSet,
    UnidadDeMedidaViewSet,
)
from ewoa.inventory.views.dashboard import DashboardViewSet
from ewoa.inventory.views.grafico_ventas import GraficoVentasViewSet
from ewoa.inventory.views.grupo import GrupoReadViewSet, GrupoViewSet, SubgrupoViewSet
from ewoa.inventory.views.informe_gastos import InformeGastosView
from ewoa.inventory.views.informes_varios import InformesVariosViewSet
from ewoa.inventory.views.kardex_consolidado import KardexConsolidadoExportPdfView
from ewoa.inventory.views.kardex_detallado import KardexDetalladoExportPdfView
from ewoa.inventory.views.producto_etiqueta import ProductoEtiquetaViewSet
from ewoa.inventory.views.producto_tercero_mapeo import ProductoTerceroMapeoViewSet
from ewoa.inventory.views.productos import (
    CodigoBarrasViewSet,
    KitComponenteViewSet,
    ProductoViewSet,
)
from ewoa.inventory.views.productos_mas_vendidos import ProductosMasVendidosExportView
from ewoa.inventory.views.resoluciones import ResolucionesViewSet
from ewoa.inventory.views.resumen_ventas import ResumenVentasViewSet
from ewoa.inventory.views.saldos_detallado import SaldosDetalladoExportView
from ewoa.inventory.views.saldos_resumido import SaldosResumidoExportPdfView
from ewoa.inventory.views.tasa_impuesto import (
    DianMotivosNotasDCViewSet,
    DianTiposOperacionesViewSet,
    TarifaIbuaCabeceraViewSet,
    TarifaIcuiViewSet,
    TarifaImpuestoCigarrilloTarifaViewSet,
    TarifaImpuestoIbuaDetalleViewSet,
    TarifaImpuestoLicorTarifaViewSet,
    TarifaIncViewSet,
    TarifaIvaViewSet,
    TipoImpuestoLicorTipoViewSet,
)
from ewoa.inventory.views.tipo_inventario import TipoDeInventarioViewSet

from .views.bodega import BodegaViewSet
from .views.certificado_digital import (
    HabilitacionDianCertificadoViewSet,
    SubirCertificadoRPAView,
)
from .views.correo_factura_compra import CorreoFacturaCompraViewSet
from .views.documento_generacion import DocumentoGeneracionViewSet
from .views.documentos import (
    DocumentoElectronicoViewSet,
    DocumentoItemViewSet,
    DocumentoViewSet,
    SaldoProductoLogViewSet,
    SaldoProductoViewSet,
    TmpSaldosVerificacionViewSet,
)
from .views.faclatam import FaclatamViewSet
from .views.facturacion_masiva import FacturacionMasivaViewSet
from .views.forma_pago import FormaDePagoViewSet
from .views.gasto import CategoriaGastoViewSet, GastoViewSet
from .views.gasto_documento import GastoDocumentoViewSet
from .views.importar_movimientos_facturacion import (
    ImportarMovimientosFacturacionViewSet,
)
from .views.importar_saldos_inventario import ImportarSaldosInventarioViewSet
from .views.medio_pago import MedioDePagoViewSet, MedioPagoDianViewSet
from .views.resolucion_pruebas_faclatam import OperadorTecnologicoViewSet
from .views.tipo_documento import (
    TipoDocumentoConfiguracionViewSet,
    TipoDocumentoConsecutivoViewSet,
    TipoDocumentoViewSet,
)

app_name = "inventory"

read_router = DefaultRouter()

crud_router = DefaultRouter()
crud_router.register("bodegas", BodegaViewSet, basename="bodegas")
crud_router.register("formas-pago", FormaDePagoViewSet, basename="formas-pago")
crud_router.register("gastos", GastoViewSet, basename="gastos")
crud_router.register(
    "categorias-gasto", CategoriaGastoViewSet, basename="categorias-gasto"
)
crud_router.register(
    "gasto-documento", GastoDocumentoViewSet, basename="gasto-documento"
)
crud_router.register(
    "documento-generacion",
    DocumentoGeneracionViewSet,
    basename="documento-generacion",
)
crud_router.register("medio-de-pago", MedioDePagoViewSet, basename="medio-de-pago")
crud_router.register(
    "dian-medios-de-pago", MedioPagoDianViewSet, basename="dian-medios-de-pago"
)
read_router.register("grupo", GrupoReadViewSet, basename="grupo-read")
crud_router.register("producto-grupo", GrupoViewSet, basename="producto-grupo")
crud_router.register(
    "subgrupo-productos", SubgrupoViewSet, basename="subgrupo-productos"
)
crud_router.register(
    "tipos-inventario", TipoDeInventarioViewSet, basename="tipos-inventario"
)
crud_router.register(
    "tipos-documentos-inv", TipoDocumentoViewSet, basename="tipos-documentos-inv"
)
crud_router.register(
    "consecutivo-tipos-documentos-inv",
    TipoDocumentoConsecutivoViewSet,
    basename="consecutivo-tipos-documentos-inv",
)
crud_router.register("tarifa-iva", TarifaIvaViewSet, basename="tarifa-iva")
crud_router.register("tarifa-inc", TarifaIncViewSet, basename="tarifa-inc")
crud_router.register(
    "tarifa-impuesto-ibua-detalle",
    TarifaImpuestoIbuaDetalleViewSet,
    basename="tarifa-impuesto-ibua-detalle",
)
crud_router.register(
    "tarifa-impuesto-ibua-cabecera",
    TarifaIbuaCabeceraViewSet,
    basename="tarifa-impuesto-ibua-cabecera",
)
crud_router.register("tarifa-icui", TarifaIcuiViewSet, basename="tarifa-icui")
crud_router.register(
    "impuesto-licor/tipo",
    TipoImpuestoLicorTipoViewSet,
    basename="impuesto-licor-tipo",
)
crud_router.register(
    "impuesto-licor/tarifa",
    TarifaImpuestoLicorTarifaViewSet,
    basename="tarifa-impuesto-licor-tarifa",
)
crud_router.register(
    "impuesto-cigarrillo/tarifa",
    TarifaImpuestoCigarrilloTarifaViewSet,
    basename="impuesto-cigarrillo-tarifa",
)
crud_router.register("unidad-medida", UnidadDeMedidaViewSet, basename="unidad-medida")
crud_router.register(
    "dian-unidad-medida", UnidadDeMedidaDianViewSet, basename="dian-unidad-medida"
)
crud_router.register("resoluciones", ResolucionesViewSet, basename="resoluciones")
crud_router.register("productos", ProductoViewSet, basename="productos")
crud_router.register(
    "producto-tercero-mapeo",
    ProductoTerceroMapeoViewSet,
    basename="producto-tercero-mapeo",
)
crud_router.register("productos-kit", KitComponenteViewSet, basename="productos-kit")
crud_router.register(
    "producto-etiquetas", ProductoEtiquetaViewSet, basename="producto-etiquetas"
)
crud_router.register("documentos-inv", DocumentoViewSet, basename="documentos-inv")
crud_router.register(
    "importar-movimientos-facturacion",
    ImportarMovimientosFacturacionViewSet,
    basename="importar-movimientos-facturacion",
)
crud_router.register(
    "importar-saldos-inventario",
    ImportarSaldosInventarioViewSet,
    basename="importar-saldos-inventario",
)
crud_router.register(
    "facturacion-masiva",
    FacturacionMasivaViewSet,
    basename="facturacion-masiva",
)
crud_router.register(
    "correo-factura-compra",
    CorreoFacturaCompraViewSet,
    basename="correo-factura-compra",
)
crud_router.register(
    "items-documento-inv", DocumentoItemViewSet, basename="items-documento-inv"
)
crud_router.register(
    "documentos-electronico",
    DocumentoElectronicoViewSet,
    basename="documentos-electronico",
)
crud_router.register(
    "dian-motivos-notas-dc", DianMotivosNotasDCViewSet, basename="dian-motivos-notas-dc"
)
crud_router.register(
    "dian-tipos-operaciones",
    DianTiposOperacionesViewSet,
    basename="dian-tipos-operaciones",
)
crud_router.register(
    "tipos-documentos-configuracion",
    TipoDocumentoConfiguracionViewSet,
    basename="tipos-documentos-configuracion",
)
crud_router.register(
    "saldo-productos", SaldoProductoViewSet, basename="saldo-productos"
)
crud_router.register("faclatam", FaclatamViewSet, basename="faclatam")
crud_router.register(
    "saldo-productos-logs", SaldoProductoLogViewSet, basename="saldo-productos-logs"
)
crud_router.register(
    "saldos",
    TmpSaldosVerificacionViewSet,
    basename="saldos",
)
crud_router.register(
    "productos-codigo-barras",
    CodigoBarrasViewSet,
    basename="productos-codigo-barras",
)

crud_router.register(
    "informe/grafico-ventas",
    GraficoVentasViewSet,
    basename="grafico-ventas",
)
crud_router.register(
    "kardex-detallado-export",
    KardexDetalladoExportPdfView,
    basename="kardex-detallado-export",
)
crud_router.register(
    "kardex-consolidado-export",
    KardexConsolidadoExportPdfView,
    basename="kardex-consolidado-export",
)
crud_router.register(
    "saldos-detallado-export",
    SaldosDetalladoExportView,
    basename="saldos-detallado-export",
)
crud_router.register(
    "saldos-resumido-export",
    SaldosResumidoExportPdfView,
    basename="saldos-resumido-export",
)
crud_router.register(
    "resumen-ventas",
    ResumenVentasViewSet,
    basename="resumen-ventas",
)
crud_router.register(
    "informe",
    InformesVariosViewSet,
    basename="informe",
)
crud_router.register(
    "productos-mas-vendidos",
    ProductosMasVendidosExportView,
    basename="productos-mas-vendidos",
)
# Dashboard
crud_router.register(
    "dashboard",
    DashboardViewSet,
    basename="dashboard",
)


# Router habilitación DIAN (certificado)
# → inventario/habilitacion-dian/certificado/subir/
habilitacion_dian_router = DefaultRouter()
habilitacion_dian_router.register(
    "certificado",
    HabilitacionDianCertificadoViewSet,
    basename="habilitacion-dian-certificado",
)

# Router operador tecnológico → inventario/operador-tecnologico/resolucion-pruebas/
operador_tecnologico_router = DefaultRouter()
operador_tecnologico_router.register(
    "",
    OperadorTecnologicoViewSet,
    basename="operador-tecnologico",
)

urlpatterns = [
    path("read/", include(read_router.urls)),
    path("", include(crud_router.urls)),
    path(
        "informe-gastos/",
        InformeGastosView.as_view(),
        name="informe-gastos",
    ),
    path("habilitacion-dian/", include(habilitacion_dian_router.urls)),
    path(
        "habilitacion-dian/certificado/subir-rpa/",
        SubirCertificadoRPAView.as_view(),
        name="habilitacion-dian-certificado-subir-rpa",
    ),
    path("operador-tecnologico/", include(operador_tecnologico_router.urls)),
]
