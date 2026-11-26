from django.conf import settings
from django.urls import include, path
from rest_framework.routers import DefaultRouter, SimpleRouter

from ewoa.cxp.views.comprobante_egreso_cxp import ComprobanteEgresoCxpViewSet
from ewoa.cxp.views.consecutivo_egreso_cxp import ConsecutivoEgresoCxpViewSet
from ewoa.cxp.views.consecutivo_nota_credito_cxp import ConsecutivoNotaCreditoCxpViewSet
from ewoa.cxp.views.cuentas_por_pagar_edades import CuentasPorPagarEdadesView
from ewoa.cxp.views.documento_cxp import DocumentoInterfazCxpViewSet
from ewoa.cxp.views.extracto_cliente import ExtractoClienteCxpView
from ewoa.cxp.views.importar_cartera import ImportarCarteraCxpViewSet
from ewoa.cxp.views.movimiento_cxp import MovimientoCxpView
from ewoa.cxp.views.obligaciones_con_saldo import ObligacionesConSaldoView
from ewoa.cxp.views.verificacion_saldos_cxp import VerificacionSaldosCxpView

app_name = "cxp"

if settings.DEBUG:
    router = DefaultRouter()
else:
    router = SimpleRouter()

router.register(
    "importar-cartera",
    ImportarCarteraCxpViewSet,
    basename="cxp-importar-cartera",
)
router.register(
    "comprobante-egreso",
    ComprobanteEgresoCxpViewSet,
    basename="cxp-comprobante-egreso",
)
router.register(
    "documento",
    DocumentoInterfazCxpViewSet,
    basename="cxp-documento-interfaz",
)
router.register(
    "consecutivo-egreso",
    ConsecutivoEgresoCxpViewSet,
    basename="cxp-consecutivo-egreso",
)
router.register(
    "consecutivo-nota-credito",
    ConsecutivoNotaCreditoCxpViewSet,
    basename="cxp-consecutivo-nota-credito",
)

urlpatterns = [
    path(
        "informe/cuentas-por-pagar-edades/",
        CuentasPorPagarEdadesView.as_view(),
        name="cxp-cuentas-por-pagar-edades",
    ),
    path(
        "informe/movimiento/",
        MovimientoCxpView.as_view(),
        name="cxp-movimiento",
    ),
    path(
        "informe/extracto-cliente/",
        ExtractoClienteCxpView.as_view(),
        name="cxp-extracto-cliente",
    ),
    # Compatibilidad temporal de ruta legada.
    path(
        "comprobante-egreso/<int:pk>/anular/",
        ComprobanteEgresoCxpViewSet.as_view({"post": "anular"}),
        name="cxp-comprobante-egreso-anular-legacy",
    ),
    path(
        "obligaciones-con-saldo/",
        ObligacionesConSaldoView.as_view(),
        name="cxp-obligaciones-con-saldo",
    ),
    path(
        "saldos/verificar/",
        VerificacionSaldosCxpView.as_view(),
        name="cxp-verificar-saldos",
    ),
    path("", include(router.urls)),
]
