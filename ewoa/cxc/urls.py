from django.conf import settings
from django.urls import include, path
from rest_framework.routers import DefaultRouter, SimpleRouter

from ewoa.cxc.views.cartera_edades import CarteraEdadesCxcView
from ewoa.cxc.views.catalogos_cxc import (
    ConsecutivoNotaCreditoCxcViewSet,
    ConsecutivoReciboCxcViewSet,
)
from ewoa.cxc.views.configuracion_cxc import ConfiguracionCxcView
from ewoa.cxc.views.documento_cxc import DocumentoInterfazCxcViewSet
from ewoa.cxc.views.extracto_bancario_cxc import (
    ExtractoBancarioAprobarView,
    ExtractoBancarioAsignarView,
    ExtractoBancarioEjecucionDetailView,
    ExtractoBancarioEjecucionListView,
    ExtractoBancarioLimiteView,
    ExtractoBancarioRechazarView,
    ExtractoBancarioUploadView,
)
from ewoa.cxc.views.extracto_cliente import ExtractoClienteCxcView
from ewoa.cxc.views.facturas_con_saldo import FacturasConSaldoView
from ewoa.cxc.views.importar_cartera import ImportarCarteraCxcViewSet
from ewoa.cxc.views.movimiento_cxc import (
    MovimientoCxcView,
    MovimientoInfClienteFacturaCxcView,
    MovimientoInfRelacionTipoCxcView,
    MovimientoInfTotalClienteCxcView,
)
from ewoa.cxc.views.recibo_cxc import ReciboCxcViewSet
from ewoa.cxc.views.saldo_anticipo_tercero import SaldoAnticipoTerceroView
from ewoa.cxc.views.verificacion_saldos_cxc import (
    VerificacionSaldosCxcBuscarDocumentosView,
    VerificacionSaldosCxcEjecucionDetailView,
    VerificacionSaldosCxcEjecucionListView,
    VerificacionSaldosCxcEjecutarView,
)

app_name = "cxc"

if settings.DEBUG:
    router = DefaultRouter()
else:
    router = SimpleRouter()

router.register(
    "importar-cartera",
    ImportarCarteraCxcViewSet,
    basename="cxc-importar-cartera",
)
router.register(
    "documento",
    DocumentoInterfazCxcViewSet,
    basename="cxc-documento",
)
router.register(
    "consecutivo-recibo",
    ConsecutivoReciboCxcViewSet,
    basename="cxc-consecutivo-recibo",
)
router.register(
    "consecutivo-nota-credito",
    ConsecutivoNotaCreditoCxcViewSet,
    basename="cxc-consecutivo-nota-credito",
)
router.register(
    "recibo",
    ReciboCxcViewSet,
    basename="cxc-recibo",
)

urlpatterns = [
    path(
        "informe/cartera-edades/",
        CarteraEdadesCxcView.as_view(),
        name="cxc-cartera-edades",
    ),
    path(
        "informe/extracto-cliente/",
        ExtractoClienteCxcView.as_view(),
        name="cxc-extracto-cliente",
    ),
    path(
        "informe/movimiento/",
        MovimientoCxcView.as_view(),
        name="cxc-movimiento",
    ),
    path(
        "informe/movimiento-inf-total-cliente/",
        MovimientoInfTotalClienteCxcView.as_view(),
        name="cxc-movimiento-inf-total-cliente",
    ),
    path(
        "informe/movimiento-inf-cliente-factura/",
        MovimientoInfClienteFacturaCxcView.as_view(),
        name="cxc-movimiento-inf-cliente-factura",
    ),
    path(
        "informe/movimiento-inf-relacion-tipo/",
        MovimientoInfRelacionTipoCxcView.as_view(),
        name="cxc-movimiento-inf-relacion-tipo",
    ),
    path("configuracion/", ConfiguracionCxcView.as_view(), name="cxc-configuracion"),
    path(
        "facturas-con-saldo/",
        FacturasConSaldoView.as_view(),
        name="cxc-facturas-con-saldo",
    ),
    path(
        "saldo-anticipo-tercero/",
        SaldoAnticipoTerceroView.as_view(),
        name="cxc-saldo-anticipo-tercero",
    ),
    path(
        "verificacion-saldos/buscar-documentos/",
        VerificacionSaldosCxcBuscarDocumentosView.as_view(),
        name="cxc-verificacion-saldos-buscar-documentos",
    ),
    path(
        "verificacion-saldos/ejecutar/",
        VerificacionSaldosCxcEjecutarView.as_view(),
        name="cxc-verificacion-saldos-ejecutar",
    ),
    path(
        "verificacion-saldos/ejecuciones/",
        VerificacionSaldosCxcEjecucionListView.as_view(),
        name="cxc-verificacion-saldos-ejecuciones",
    ),
    path(
        "verificacion-saldos/ejecuciones/<int:pk>/",
        VerificacionSaldosCxcEjecucionDetailView.as_view(),
        name="cxc-verificacion-saldos-ejecucion-detalle",
    ),
    path(
        "extracto-bancario/limite/",
        ExtractoBancarioLimiteView.as_view(),
        name="cxc-extracto-bancario-limite",
    ),
    path(
        "extracto-bancario/upload/",
        ExtractoBancarioUploadView.as_view(),
        name="cxc-extracto-bancario-upload",
    ),
    path(
        "extracto-bancario/ejecuciones/",
        ExtractoBancarioEjecucionListView.as_view(),
        name="cxc-extracto-bancario-ejecuciones",
    ),
    path(
        "extracto-bancario/ejecuciones/<int:pk>/",
        ExtractoBancarioEjecucionDetailView.as_view(),
        name="cxc-extracto-bancario-ejecucion-detalle",
    ),
    path(
        "extracto-bancario/ejecuciones/<int:pk>/aprobar/",
        ExtractoBancarioAprobarView.as_view(),
        name="cxc-extracto-bancario-aprobar",
    ),
    path(
        "extracto-bancario/ejecuciones/<int:pk>/rechazar/",
        ExtractoBancarioRechazarView.as_view(),
        name="cxc-extracto-bancario-rechazar",
    ),
    path(
        "extracto-bancario/movimientos/<int:pk>/asignar/",
        ExtractoBancarioAsignarView.as_view(),
        name="cxc-extracto-bancario-asignar",
    ),
    path("", include(router.urls)),
]
