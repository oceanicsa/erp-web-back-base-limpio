from django.urls import include, path
from rest_framework.routers import DefaultRouter

from ewoa.pos.views.bodega_impresora import (
    BodegaImpresoraGuardarView,
    BodegaImpresoraListView,
    PosControlDiarioAbrirMonederoView,
)
from ewoa.pos.views.configuracion import PosConfiguracionView
from ewoa.pos.views.consecutivo_recibo_egreso import PosConsecutivoReciboEgresoViewSet
from ewoa.pos.views.consecutivo_recibo_ingreso import PosConsecutivoReciboIngresoViewSet
from ewoa.pos.views.control_diario import (
    PosControlDiarioCerrarValidarView,
    PosControlDiarioCerrarView,
    PosControlDiarioContextoView,
    PosControlDiarioCuadreCajaView,
    PosControlDiarioReabrirView,
    PosControlDiarioView,
)
from ewoa.pos.views.documento import PosDocumentoViewSet
from ewoa.pos.views.documento_comanda import DocumentoComandaView
from ewoa.pos.views.documento_comanda_impresion_printnode import (
    DocumentoComandaImpresionPrintnodeView,
)
from ewoa.pos.views.documento_comanda_pdf import DocumentoComandaPdfView
from ewoa.pos.views.documento_factura_impresion_printnode import (
    DocumentoFacturaImpresionPrintnodeView,
)
from ewoa.pos.views.documento_precuenta_impresion_printnode import (
    DocumentoPrecuentaImpresionPrintnodeView,
)
from ewoa.pos.views.forma_pago_recibo_sugerida import FormaPagoReciboSugeridaView
from ewoa.pos.views.grupos_productos import GruposProductosViewSet
from ewoa.pos.views.informe_consecutivos_faltantes import (
    InformeConsecutivosFaltantesView,
)
from ewoa.pos.views.informe_cuadre_caja import InformeCuadreCajaView
from ewoa.pos.views.informe_domicilios import InformeDomiciliosView
from ewoa.pos.views.informe_facturas_detalladas_pos import (
    InformeFacturasDetalladasPosView,
)
from ewoa.pos.views.informe_facturas_no_pagadas_anuladas import (
    InformeFacturasNoPagadasAnuladasView,
)
from ewoa.pos.views.informe_historial_documentos_movimientos import (
    InformeHistorialDocumentosMovimientosView,
)
from ewoa.pos.views.informe_kds_tiempos import (
    InformeKdsInformePdfView,
    InformeKdsInformeView,
)
from ewoa.pos.views.informe_propinas import InformePropinasView
from ewoa.pos.views.informe_resumen_ventas_pos import InformeResumenVentasPosView
from ewoa.pos.views.informe_tirilla_cierre import InformeTirillaCierreView
from ewoa.pos.views.informe_ventas_forma_pago import InformeVentasFormaPagoView
from ewoa.pos.views.informe_ventas_pos import InformeVentasPosView
from ewoa.pos.views.item_documento import PosItemDocumentoViewSet
from ewoa.pos.views.kds_pedidos import KdsPedidosView
from ewoa.pos.views.kds_preparar_item import (
    DocumentoComandaPrepararItemView,
    DocumentoComandaPrepararTodosItemsView,
)
from ewoa.pos.views.kds_reiniciar_pruebas import DocumentoComandaReiniciarKdsPruebasView
from ewoa.pos.views.kds_seccion import KdsSeccionViewSet
from ewoa.pos.views.mesas_bodega import MesasBodegaView
from ewoa.pos.views.monedero_apertura import (
    PosMonederoAperturaListView,
    PosMonederoAperturaRegistrarView,
)
from ewoa.pos.views.print_bridge import (
    PrintBridgeActivarGratisView,
    PrintBridgeAgentHeartbeatView,
    PrintBridgeAgentPrintersSyncView,
    PrintBridgeAgentRefreshView,
    PrintBridgeAgentRegisterView,
    PrintBridgeDownloadView,
    PrintBridgeEnrollCreateView,
    PrintBridgeJobAckView,
    PrintBridgeJobsPendingView,
    PrintBridgePrintersView,
    PrintBridgeResetView,
    PrintBridgeStatusView,
    PrintBridgeTestPrintView,
)
from ewoa.pos.views.printnode_wizard import PrintNodeConfigView, PrintNodePrintersView
from ewoa.pos.views.proceso_diario_config_avisos import ProcesoDiarioConfigAvisosView
from ewoa.pos.views.recibo_egreso import PosReciboEgresoViewSet
from ewoa.pos.views.recibo_ingreso import PosReciboIngresoViewSet
from ewoa.pos.views.seccion_bodega import PosSeccionBodegaViewSet
from ewoa.pos.views.seccion_mesa import PosSeccionMesaViewSet

app_name = "pos"

router = DefaultRouter()
router.register("kds_secciones", KdsSeccionViewSet, basename="kds-secciones")
router.register("secciones", PosSeccionBodegaViewSet, basename="secciones")
router.register("mesas", PosSeccionMesaViewSet, basename="mesas")
router.register("mesas-bodega", MesasBodegaView, basename="mesas-bodega")
router.register("grupos-productos", GruposProductosViewSet, basename="grupos-productos")
router.register("item-documento", PosItemDocumentoViewSet, basename="item-documento")
router.register("documento", PosDocumentoViewSet, basename="documento")
router.register(
    "consecutivo-recibo-ingreso",
    PosConsecutivoReciboIngresoViewSet,
    basename="consecutivo-recibo-ingreso",
)
router.register(
    "recibo-ingreso",
    PosReciboIngresoViewSet,
    basename="recibo-ingreso",
)
router.register(
    "consecutivo-recibo-egreso",
    PosConsecutivoReciboEgresoViewSet,
    basename="consecutivo-recibo-egreso",
)
router.register(
    "recibo-egreso",
    PosReciboEgresoViewSet,
    basename="recibo-egreso",
)

urlpatterns = [
    path(
        "informe/cuadre-caja/",
        InformeCuadreCajaView.as_view(),
        name="informe-cuadre-caja",
    ),
    path(
        "informe/tirilla-cierre/",
        InformeTirillaCierreView.as_view(),
        name="informe-tirilla-cierre",
    ),
    path(
        "informe/kds-informe/",
        InformeKdsInformeView.as_view(),
        name="informe-kds-informe",
    ),
    path(
        "informe/kds-informe/pdf/",
        InformeKdsInformePdfView.as_view(),
        name="informe-kds-informe-pdf",
    ),
    path(
        "control-diario/cuadre-caja/",
        PosControlDiarioCuadreCajaView.as_view(),
        name="control-diario-cuadre-caja",
    ),
    path(
        "control-diario/contexto/",
        PosControlDiarioContextoView.as_view(),
        name="control-diario-contexto",
    ),
    path(
        "control-diario/abrir-monedero/",
        PosControlDiarioAbrirMonederoView.as_view(),
        name="control-diario-abrir-monedero",
    ),
    path(
        "monedero-aperturas/",
        PosMonederoAperturaListView.as_view(),
        name="monedero-aperturas-list",
    ),
    path(
        "monedero-aperturas/registrar/",
        PosMonederoAperturaRegistrarView.as_view(),
        name="monedero-aperturas-registrar",
    ),
    path(
        "bodegas-impresoras/",
        BodegaImpresoraListView.as_view(),
        name="bodegas-impresoras-list",
    ),
    path(
        "bodegas-impresoras/guardar/",
        BodegaImpresoraGuardarView.as_view(),
        name="bodegas-impresoras-guardar",
    ),
    path(
        "control-diario/reabrir/",
        PosControlDiarioReabrirView.as_view(),
        name="control-diario-reabrir",
    ),
    path(
        "control-diario/cerrar/validar/",
        PosControlDiarioCerrarValidarView.as_view(),
        name="control-diario-cerrar-validar",
    ),
    path(
        "control-diario/cerrar/",
        PosControlDiarioCerrarView.as_view(),
        name="control-diario-cerrar",
    ),
    path(
        "control-diario/",
        PosControlDiarioView.as_view(),
        name="control-diario",
    ),
    path(
        "documento/<int:pk>/comanda/reiniciar-pruebas",
        DocumentoComandaReiniciarKdsPruebasView.as_view(),
        name="documento-comanda-reiniciar-pruebas",
    ),
    path(
        "documento/<int:pk>/comanda/preparar-item",
        DocumentoComandaPrepararItemView.as_view(),
        name="documento-comanda-preparar-item",
    ),
    path(
        "documento/<int:pk>/comanda/preparar-todos-items",
        DocumentoComandaPrepararTodosItemsView.as_view(),
        name="documento-comanda-preparar-todos-items",
    ),
    path(
        "documento/<int:pk>/comanda",
        DocumentoComandaView.as_view(),
        name="documento-comanda",
    ),
    path(
        "documento/<int:pk>/comanda/imprimir-printnode",
        DocumentoComandaImpresionPrintnodeView.as_view(),
        name="documento-comanda-imprimir-printnode",
    ),
    path(
        "documento/<int:pk>/comanda/pdf",
        DocumentoComandaPdfView.as_view(),
        name="documento-comanda-pdf",
    ),
    path(
        "documento/<int:pk>/precuenta/imprimir-printnode",
        DocumentoPrecuentaImpresionPrintnodeView.as_view(),
        name="documento-precuenta-imprimir-printnode",
    ),
    path(
        "documento/<int:pk>/imprimir-printnode",
        DocumentoFacturaImpresionPrintnodeView.as_view(),
        name="documento-factura-imprimir-printnode",
    ),
    path("kds-pedidos/", KdsPedidosView.as_view(), name="kds-pedidos"),
    path(
        "printnode/config/",
        PrintNodeConfigView.as_view(),
        name="printnode-config",
    ),
    path(
        "printnode/printers/",
        PrintNodePrintersView.as_view(),
        name="printnode-printers",
    ),
    path(
        "print-bridge/test-print/",
        PrintBridgeTestPrintView.as_view(),
        name="print-bridge-test-print",
    ),
    path(
        "print-bridge/status/",
        PrintBridgeStatusView.as_view(),
        name="print-bridge-status",
    ),
    path(
        "print-bridge/activar-gratis/",
        PrintBridgeActivarGratisView.as_view(),
        name="print-bridge-activar-gratis",
    ),
    path(
        "print-bridge/download/<str:platform>/",
        PrintBridgeDownloadView.as_view(),
        name="print-bridge-download",
    ),
    path(
        "print-bridge/printers/",
        PrintBridgePrintersView.as_view(),
        name="print-bridge-printers",
    ),
    path(
        "print-bridge/enroll/",
        PrintBridgeEnrollCreateView.as_view(),
        name="print-bridge-enroll",
    ),
    path(
        "print-bridge/reset/",
        PrintBridgeResetView.as_view(),
        name="print-bridge-reset",
    ),
    path(
        "print-bridge/agents/register/",
        PrintBridgeAgentRegisterView.as_view(),
        name="print-bridge-agent-register",
    ),
    path(
        "print-bridge/agents/refresh/",
        PrintBridgeAgentRefreshView.as_view(),
        name="print-bridge-agent-refresh",
    ),
    path(
        "print-bridge/agents/printers/sync/",
        PrintBridgeAgentPrintersSyncView.as_view(),
        name="print-bridge-printers-sync",
    ),
    path(
        "print-bridge/agents/heartbeat/",
        PrintBridgeAgentHeartbeatView.as_view(),
        name="print-bridge-heartbeat",
    ),
    path(
        "print-bridge/jobs/pending/",
        PrintBridgeJobsPendingView.as_view(),
        name="print-bridge-jobs-pending",
    ),
    path(
        "print-bridge/jobs/<int:job_id>/ack/",
        PrintBridgeJobAckView.as_view(),
        name="print-bridge-job-ack",
    ),
    path("configuracion/", PosConfiguracionView.as_view(), name="configuracion"),
    path(
        "proceso-diario/avisos-cambio-config/",
        ProcesoDiarioConfigAvisosView.as_view(),
        name="proceso-diario-avisos-cambio-config",
    ),
    path("informe-ventas/", InformeVentasPosView.as_view(), name="informe-ventas"),
    path(
        "informe/ventas-agrupadas/",
        InformeVentasPosView.as_view(),
        name="informe-ventas-agrupadas",
    ),
    path(
        "informe/facturas-no-pagadas-anuladas/",
        InformeFacturasNoPagadasAnuladasView.as_view(),
        name="informe-facturas-no-pagadas-anuladas",
    ),
    path(
        "informe/resumen-ventas/",
        InformeResumenVentasPosView.as_view(),
        name="informe-resumen-ventas-pos",
    ),
    path(
        "informe/facturas-detalladas/",
        InformeFacturasDetalladasPosView.as_view(),
        name="informe-facturas-detalladas-pos",
    ),
    path(
        "informe/historial-documentos-movimientos/",
        InformeHistorialDocumentosMovimientosView.as_view(),
        name="informe-historial-documentos-movimientos",
    ),
    path(
        "forma-pago-recibo-ingreso/",
        FormaPagoReciboSugeridaView.as_view(),
        name="forma-pago-recibo-ingreso-sugerir",
    ),
    path(
        "informe/ventas-forma-pago/",
        InformeVentasFormaPagoView.as_view(),
        name="informe-ventas-forma-pago",
    ),
    path(
        "informe/propinas/",
        InformePropinasView.as_view(),
        name="informe-propinas",
    ),
    path(
        "informe/domicilios/",
        InformeDomiciliosView.as_view(),
        name="informe-domicilios",
    ),
    path(
        "informe/consecutivos-faltantes/",
        InformeConsecutivosFaltantesView.as_view(),
        name="informe-consecutivos-faltantes",
    ),
    path("", include(router.urls)),
]
