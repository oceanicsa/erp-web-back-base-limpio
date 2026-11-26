"""Rutas API del módulo contabilidad.

Prefijo global: /api/contabilidad/
"""

from django.conf import settings
from django.urls import include, path
from rest_framework.routers import DefaultRouter, SimpleRouter

from ewoa.conciliacion.views.auxiliar_view import ConciliacionAuxiliarView
from ewoa.contabilidad.views.activo_fijo import ActivoFijoViewSet
from ewoa.contabilidad.views.activo_fijo_documento import ActivoFijoDocumentoViewSet
from ewoa.contabilidad.views.auxiliar_contable import AuxiliarContableView
from ewoa.contabilidad.views.balance_general import BalanceGeneralInformeView
from ewoa.contabilidad.views.balance_prueba import BalancePruebaView
from ewoa.contabilidad.views.borrador_impuesto import (
    BorradorImpuestoCasillasView,
    BorradorImpuestoDeclaracionesView,
    BorradorImpuestoIcaActividadDetalleView,
    BorradorImpuestoIcaActividadesView,
    BorradorImpuestoParametrizacionView,
    BorradorImpuestoPreviewCalcularView,
    BorradorImpuestoPreviewInformeView,
    BorradorImpuestoPreviewValoresView,
    BorradorImpuestoPreviewView,
    BorradorImpuestoTiposView,
)
from ewoa.contabilidad.views.certificado_retefuente import CertificadoRetefuenteView
from ewoa.contabilidad.views.certificado_reteica import CertificadoReteicaView
from ewoa.contabilidad.views.cierre_contable import CierreContableDefinirViewSet
from ewoa.contabilidad.views.cierre_contable_generacion import (
    CierreContableGeneracionViewSet,
)
from ewoa.contabilidad.views.comparativo import (
    ComparativoCuentaPeriodoInformeView,
    ComparativoCuentasRangoPeriodosInformeView,
    ComparativoGruposCuentasInformeView,
    ComparativoTerceroInformeView,
)
from ewoa.contabilidad.views.concepto_retencion import ConceptoRetencionViewSet
from ewoa.contabilidad.views.conciliacion_contabilizar import (
    ConciliacionContabilizarView,
)
from ewoa.contabilidad.views.config_conceptos_cxp import ConfigConceptosCxpView
from ewoa.contabilidad.views.config_conceptos_venta import ConfigConceptosVentaView
from ewoa.contabilidad.views.config_rete_ica import ConfigReteIcaViewSet
from ewoa.contabilidad.views.configuracion_contabilidad import (
    ConfiguracionContabilidadFirmasImagenView,
    ConfiguracionContabilidadFirmasView,
)
from ewoa.contabilidad.views.consultas_dian.config import ConsultasDianConfigView
from ewoa.contabilidad.views.consultas_dian.consultas import (
    ConsultasDianFormulariosView,
    ConsultasDianObligacionesView,
    ConsultasDianReciboPagoView,
    ConsultasDianRentaView,
    ConsultasDianRutView,
    ConsultasDianVencimientosView,
)
from ewoa.contabilidad.views.consultas_dian.cupo import ConsultasDianCupoView
from ewoa.contabilidad.views.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisarDetalleView,
    ContabilidadIaPorRevisarReintentarView,
    ContabilidadIaPorRevisarResolverView,
)
from ewoa.contabilidad.views.contabilidad_metodo_ia import (
    ContabilidadIaPorRevisarView,
    ContabilidadMetodoIaProbarView,
    ContabilidadMetodoIaView,
)
from ewoa.contabilidad.views.contabilizacion_automatica import (
    ContabilizacionAutomaticaViewSet,
)
from ewoa.contabilidad.views.cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContableViewSet,
)
from ewoa.contabilidad.views.cuenta_base import CuentaBaseRetencionViewSet
from ewoa.contabilidad.views.depreciacion import (
    ActivoFijoDepreciacionViewSet,
    DepreciacionPeriodoView,
    ReglaDepreciacionCatalogoView,
)
from ewoa.contabilidad.views.dian_exogena_columna_destino import (
    DianExogenaColumnaDestinoListView,
)
from ewoa.contabilidad.views.dian_exogena_concepto import DianExogenaConceptoViewSet
from ewoa.contabilidad.views.dian_exogena_cuenta import DianExogenaCuentaContableViewSet
from ewoa.contabilidad.views.dian_exogena_formato import DianExogenaFormatoViewSet
from ewoa.contabilidad.views.dian_exogena_generar import (
    DianExogenaGenerarFormatoView,
    DianExogenaGenerarTodosView,
)
from ewoa.contabilidad.views.documento_ct import DocumentoCtViewSet
from ewoa.contabilidad.views.documento_ct_item import DocumentoCtItemViewSet
from ewoa.contabilidad.views.erp_pyme_integracion import (
    ErpPymeEnvioConsultarView,
    ErpPymeEnvioDetalleView,
    ErpPymeEnvioHistorialView,
    ErpPymeEnvioMasivoEjecutarView,
    ErpPymeEnvioMasivoResumenView,
    ErpPymeEnvioReintentarView,
    ErpPymeIntegracionConfigView,
    ErpPymeIntegracionGenerarIpcTokenView,
    ErpPymeWebhookView,
)
from ewoa.contabilidad.views.estado_resultados import EstadoResultadosInformeView
from ewoa.contabilidad.views.evento_cola import EventoColaContabilidadViewSet
from ewoa.contabilidad.views.forma_pago_cuenta_contable import (
    FormaPagoCuentaContableViewSet,
)
from ewoa.contabilidad.views.gasto_cuenta_contable import GastoCuentaContableViewSet
from ewoa.contabilidad.views.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContableViewSet,
)
from ewoa.contabilidad.views.importar_saldos_contabilidad import (
    ImportarSaldosContabilidadViewSet,
)
from ewoa.contabilidad.views.indicadores_contables import (
    IndicadoresBalanceGeneralView,
    IndicadoresCarteraView,
    IndicadoresCuentasPorPagarView,
    IndicadoresDocumentosDescuadradosView,
    IndicadoresEstadoResultadosView,
    IndicadoresFlujoCajaView,
    IndicadoresProyeccionImpuestosCuentasView,
    IndicadoresProyeccionImpuestosView,
    IndicadoresResumenView,
    IndicadoresSaldosBancariosView,
)
from ewoa.contabilidad.views.informe_compras_activo_fijo import (
    InformeComprasActivoFijoView,
)
from ewoa.contabilidad.views.movimiento_consulta import MovimientoConsultaView
from ewoa.contabilidad.views.nomina_contabilidad import (
    NominaContabilizarCandidatasView,
    NominaContabilizarEjecutarView,
    NominaContabilizarPreviewView,
    NominaReglaContableCatalogoView,
    NominaReglaContableListView,
)
from ewoa.contabilidad.views.parametrizacion_asiento_depreciacion import (
    ParametrizacionAsientoDepreciacionViewSet,
)
from ewoa.contabilidad.views.parametros_contables_resumen import (
    ParametrosContablesResumenView,
)
from ewoa.contabilidad.views.plan_de_cuentas import PlanDeCuentasViewSet
from ewoa.contabilidad.views.regla_depreciacion import (
    ReglaDepreciacionActivoFijoViewSet,
    TipoActivoFijoViewSet,
)
from ewoa.contabilidad.views.saldos_fecha_cuenta import SaldosFechaCuentaView
from ewoa.contabilidad.views.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContableViewSet,
)
from ewoa.contabilidad.views.tipo_comprobante import TipoComprobanteViewSet
from ewoa.contabilidad.views.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivoViewSet,
)
from ewoa.contabilidad.views.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContableViewSet,
)
from ewoa.contabilidad.views.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContableViewSet,
)
from ewoa.contabilidad.views.uvt import UvtViewSet
from ewoa.contabilidad.views.verificacion_saldos_contables import (
    VerificacionSaldosContablesView,
)

app_name = "contabilidad"

if settings.DEBUG:
    router = DefaultRouter()
else:
    router = SimpleRouter()

router.register(
    "activo-fijo",
    ActivoFijoViewSet,
    basename="contabilidad-activo-fijo",
)
router.register(
    "activo-fijo-documento",
    ActivoFijoDocumentoViewSet,
    basename="contabilidad-activo-fijo-documento",
)
router.register(
    "plan-de-cuentas",
    PlanDeCuentasViewSet,
    basename="contabilidad-plan-de-cuentas",
)
router.register(
    "tipo-activo-fijo",
    TipoActivoFijoViewSet,
    basename="contabilidad-tipo-activo-fijo",
)
router.register(
    "regla-depreciacion-activo-fijo",
    ReglaDepreciacionActivoFijoViewSet,
    basename="contabilidad-regla-depreciacion-activo-fijo",
)
router.register(
    "tipos-comprobantes",
    TipoComprobanteViewSet,
    basename="contabilidad-tipos-comprobantes",
)
router.register(
    "consecutivos-tipos-comprobantes",
    TipoComprobanteConsecutivoViewSet,
    basename="contabilidad-consecutivos-tipos-comprobantes",
)
router.register(
    "documentos-ct",
    DocumentoCtViewSet,
    basename="contabilidad-documentos-ct",
)
router.register(
    "items-documentos-ct",
    DocumentoCtItemViewSet,
    basename="contabilidad-items-documentos-ct",
)
router.register(
    "importar-saldos",
    ImportarSaldosContabilidadViewSet,
    basename="contabilidad-importar-saldos",
)
router.register(
    "tipo-inventario-retencion-cuenta-contable",
    TipoInventarioRetencionCuentaContableViewSet,
    basename="contabilidad-tipo-inventario-retencion-cuenta-contable",
)
router.register("uvts", UvtViewSet, basename="uvts")
router.register(
    "concepto-retencion",
    ConceptoRetencionViewSet,
    basename="concepto-retencion",
)
router.register(
    "cierre-contable-definir",
    CierreContableDefinirViewSet,
    basename="contabilidad-cierre-contable-definir",
)
router.register(
    "cierre-contable",
    CierreContableGeneracionViewSet,
    basename="contabilidad-cierre-contable",
)
router.register(
    "cuenta-base",
    CuentaBaseRetencionViewSet,
    basename="contabilidad-cuenta-base",
)
router.register(
    "informacion-exogena/formato",
    DianExogenaFormatoViewSet,
    basename="contabilidad-informacion-exogena-formato",
)
router.register(
    "informacion-exogena/concepto",
    DianExogenaConceptoViewSet,
    basename="contabilidad-informacion-exogena-concepto",
)
router.register(
    "informacion-exogena/cuenta",
    DianExogenaCuentaContableViewSet,
    basename="contabilidad-informacion-exogena-cuenta",
)
router.register(
    "forma-pago-cuenta-contable",
    FormaPagoCuentaContableViewSet,
    basename="contabilidad-forma-pago-cuenta-contable",
)
router.register(
    "gasto-cuenta-contable",
    GastoCuentaContableViewSet,
    basename="contabilidad-gasto-cuenta-contable",
)
router.register(
    "gasto-retencion-cuenta-contable",
    GastoRetencionCuentaContableViewSet,
    basename="contabilidad-gasto-retencion-cuenta-contable",
)
router.register(
    "config-rete-ica",
    ConfigReteIcaViewSet,
    basename="contabilidad-config-rete-ica",
)
router.register(
    "cuenta-bancaria-caja-cuenta-contable",
    CuentaBancariaCajaCuentaContableViewSet,
    basename="contabilidad-cuenta-bancaria-caja-cuenta-contable",
)
router.register(
    "tipo-inventario-cuenta-contable",
    TipoInventarioCuentaContableViewSet,
    basename="contabilidad-tipo-inventario-cuenta-contable",
)
router.register(
    "tipo-activo-fijo-cuenta-contable",
    TipoActivoFijoCuentaContableViewSet,
    basename="contabilidad-tipo-activo-fijo-cuenta-contable",
)
router.register(
    "parametrizacion-asiento-depreciacion",
    ParametrizacionAsientoDepreciacionViewSet,
    basename="contabilidad-parametrizacion-asiento-depreciacion",
)
router.register(
    "depreciaciones/activos-fijos",
    ActivoFijoDepreciacionViewSet,
    basename="contabilidad-depreciaciones-activos-fijos",
)
router.register(
    "eventos-cola",
    EventoColaContabilidadViewSet,
    basename="contabilidad-eventos-cola",
)
router.register(
    "contabilizacion-automatica",
    ContabilizacionAutomaticaViewSet,
    basename="contabilidad-contabilizacion-automatica",
)

urlpatterns = [
    path(
        "borrador-impuestos/tipos/",
        BorradorImpuestoTiposView.as_view(),
        name="contabilidad-borrador-impuestos-tipos",
    ),
    path(
        "borrador-impuestos/casillas/",
        BorradorImpuestoCasillasView.as_view(),
        name="contabilidad-borrador-impuestos-casillas",
    ),
    path(
        "borrador-impuestos/parametrizacion/",
        BorradorImpuestoParametrizacionView.as_view(),
        name="contabilidad-borrador-impuestos-parametrizacion",
    ),
    path(
        "borrador-impuestos/preview/calcular/",
        BorradorImpuestoPreviewCalcularView.as_view(),
        name="contabilidad-borrador-impuestos-preview-calcular",
    ),
    path(
        "borrador-impuestos/preview/",
        BorradorImpuestoPreviewView.as_view(),
        name="contabilidad-borrador-impuestos-preview",
    ),
    path(
        "borrador-impuestos/preview/valores/",
        BorradorImpuestoPreviewValoresView.as_view(),
        name="contabilidad-borrador-impuestos-preview-valores",
    ),
    path(
        "borrador-impuestos/preview/informe/",
        BorradorImpuestoPreviewInformeView.as_view(),
        name="contabilidad-borrador-impuestos-preview-informe",
    ),
    path(
        "borrador-impuestos/declaraciones/",
        BorradorImpuestoDeclaracionesView.as_view(),
        name="contabilidad-borrador-impuestos-declaraciones",
    ),
    path(
        "borrador-impuestos/ica/actividades/",
        BorradorImpuestoIcaActividadesView.as_view(),
        name="contabilidad-borrador-impuestos-ica-actividades",
    ),
    path(
        "borrador-impuestos/ica/actividades/<int:actividad_id>/",
        BorradorImpuestoIcaActividadDetalleView.as_view(),
        name="contabilidad-borrador-impuestos-ica-actividad-detalle",
    ),
    path(
        "indicadores/resumen/",
        IndicadoresResumenView.as_view(),
        name="contabilidad-indicadores-resumen",
    ),
    path(
        "parametros-resumen/",
        ParametrosContablesResumenView.as_view(),
        name="contabilidad-parametros-resumen",
    ),
    path(
        "nomina/reglas/",
        NominaReglaContableListView.as_view(),
        name="contabilidad-nomina-reglas",
    ),
    path(
        "nomina/reglas/catalogo/",
        NominaReglaContableCatalogoView.as_view(),
        name="contabilidad-nomina-reglas-catalogo",
    ),
    path(
        "nomina/contabilizar/candidatas/",
        NominaContabilizarCandidatasView.as_view(),
        name="contabilidad-nomina-candidatas",
    ),
    path(
        "nomina/contabilizar/preview/",
        NominaContabilizarPreviewView.as_view(),
        name="contabilidad-nomina-preview",
    ),
    path(
        "nomina/contabilizar/",
        NominaContabilizarEjecutarView.as_view(),
        name="contabilidad-nomina-contabilizar",
    ),
    path(
        "config-conceptos-venta/",
        ConfigConceptosVentaView.as_view(),
        name="contabilidad-config-conceptos-venta",
    ),
    path(
        "config-conceptos-cxp/",
        ConfigConceptosCxpView.as_view(),
        name="contabilidad-config-conceptos-cxp",
    ),
    path(
        "indicadores/estado-resultados/",
        IndicadoresEstadoResultadosView.as_view(),
        name="contabilidad-indicadores-estado-resultados",
    ),
    path(
        "indicadores/balance-general/",
        IndicadoresBalanceGeneralView.as_view(),
        name="contabilidad-indicadores-balance-general",
    ),
    path(
        "indicadores/flujo-caja/",
        IndicadoresFlujoCajaView.as_view(),
        name="contabilidad-indicadores-flujo-caja",
    ),
    path(
        "indicadores/proyeccion-impuestos/",
        IndicadoresProyeccionImpuestosView.as_view(),
        name="contabilidad-indicadores-proyeccion-impuestos",
    ),
    path(
        "indicadores/proyeccion-impuestos/cuentas/",
        IndicadoresProyeccionImpuestosCuentasView.as_view(),
        name="contabilidad-indicadores-proyeccion-impuestos-cuentas",
    ),
    path(
        "indicadores/cartera/",
        IndicadoresCarteraView.as_view(),
        name="contabilidad-indicadores-cartera",
    ),
    path(
        "indicadores/cuentas-por-pagar/",
        IndicadoresCuentasPorPagarView.as_view(),
        name="contabilidad-indicadores-cuentas-por-pagar",
    ),
    path(
        "indicadores/saldos-bancarios/",
        IndicadoresSaldosBancariosView.as_view(),
        name="contabilidad-indicadores-saldos-bancarios",
    ),
    path(
        "indicadores/documentos-descuadrados/",
        IndicadoresDocumentosDescuadradosView.as_view(),
        name="contabilidad-indicadores-documentos-descuadrados",
    ),
    path(
        "informacion-exogena/columna-destino/",
        DianExogenaColumnaDestinoListView.as_view(),
        name="contabilidad-informacion-exogena-columna-destino",
    ),
    path(
        "informacion-exogena/generar-formato/",
        DianExogenaGenerarFormatoView.as_view(),
        name="contabilidad-informacion-exogena-generar-formato",
    ),
    path(
        "informacion-exogena/generar-todos/",
        DianExogenaGenerarTodosView.as_view(),
        name="contabilidad-informacion-exogena-generar-todos",
    ),
    path(
        "depreciaciones/reglas/",
        ReglaDepreciacionCatalogoView.as_view(),
        name="contabilidad-depreciaciones-reglas",
    ),
    path(
        "depreciaciones/periodo/<str:accion>/",
        DepreciacionPeriodoView.as_view(),
        name="contabilidad-depreciaciones-periodo",
    ),
    path(
        "ia/por-revisar/",
        ContabilidadIaPorRevisarView.as_view(),
        name="contabilidad-ia-por-revisar",
    ),
    path(
        "ia/por-revisar/<int:documento_id>/",
        ContabilidadIaPorRevisarDetalleView.as_view(),
        name="contabilidad-ia-por-revisar-detalle",
    ),
    path(
        "ia/por-revisar/<int:documento_id>/reintentar/",
        ContabilidadIaPorRevisarReintentarView.as_view(),
        name="contabilidad-ia-por-revisar-reintentar",
    ),
    path(
        "ia/por-revisar/<int:documento_id>/resolver/",
        ContabilidadIaPorRevisarResolverView.as_view(),
        name="contabilidad-ia-por-revisar-resolver",
    ),
    path(
        "informe/movimiento-consulta/",
        MovimientoConsultaView.as_view(),
        name="contabilidad-movimiento-consulta",
    ),
    path(
        "metodo-ia/",
        ContabilidadMetodoIaView.as_view(),
        name="contabilidad-metodo-ia",
    ),
    path(
        "metodo-ia/probar/",
        ContabilidadMetodoIaProbarView.as_view(),
        name="contabilidad-metodo-ia-probar",
    ),
    path(
        "configuracion/firmas/",
        ConfiguracionContabilidadFirmasView.as_view(),
        name="contabilidad-configuracion-firmas",
    ),
    path(
        "configuracion/firmas/imagen/",
        ConfiguracionContabilidadFirmasImagenView.as_view(),
        name="contabilidad-configuracion-firmas-imagen",
    ),
    path(
        "configuracion/erp-pyme/",
        ErpPymeIntegracionConfigView.as_view(),
        name="contabilidad-configuracion-erp-pyme",
    ),
    path(
        "configuracion/erp-pyme/generar-token-ipc/",
        ErpPymeIntegracionGenerarIpcTokenView.as_view(),
        name="contabilidad-configuracion-erp-pyme-generar-token-ipc",
    ),
    path(
        "erp-pyme/envios/",
        ErpPymeEnvioHistorialView.as_view(),
        name="contabilidad-erp-pyme-envios",
    ),
    path(
        "erp-pyme/envios/<int:envio_id>/",
        ErpPymeEnvioDetalleView.as_view(),
        name="contabilidad-erp-pyme-envio-detalle",
    ),
    path(
        "erp-pyme/envios/<int:envio_id>/reintentar/",
        ErpPymeEnvioReintentarView.as_view(),
        name="contabilidad-erp-pyme-envio-reintentar",
    ),
    path(
        "erp-pyme/envios/<int:envio_id>/consultar/",
        ErpPymeEnvioConsultarView.as_view(),
        name="contabilidad-erp-pyme-envio-consultar",
    ),
    path(
        "erp-pyme/envio-masivo/resumen/",
        ErpPymeEnvioMasivoResumenView.as_view(),
        name="contabilidad-erp-pyme-envio-masivo-resumen",
    ),
    path(
        "erp-pyme/envio-masivo/ejecutar/",
        ErpPymeEnvioMasivoEjecutarView.as_view(),
        name="contabilidad-erp-pyme-envio-masivo-ejecutar",
    ),
    path(
        "erp-pyme/webhook/<uuid:webhook_token>/",
        ErpPymeWebhookView.as_view(),
        name="contabilidad-erp-pyme-webhook",
    ),
    path(
        "informe/balance-general/",
        BalanceGeneralInformeView.as_view(),
        name="contabilidad-informe-balance-general",
    ),
    path(
        "informe/estado-resultados/",
        EstadoResultadosInformeView.as_view(),
        name="contabilidad-informe-estado-resultados",
    ),
    path(
        "informe/balance-prueba/",
        BalancePruebaView.as_view(),
        name="contabilidad-balance-prueba",
    ),
    path(
        "informe/auxiliar-contable/",
        AuxiliarContableView.as_view(),
        name="contabilidad-auxiliar-contable",
    ),
    path(
        "informe/saldos-fecha-cuenta/",
        SaldosFechaCuentaView.as_view(),
        name="contabilidad-informe-saldos-fecha-cuenta",
    ),
    path(
        "informe/comparativo-tercero/",
        ComparativoTerceroInformeView.as_view(),
        name="contabilidad-informe-comparativo-tercero",
    ),
    path(
        "informe/comparativo-cuenta-periodo/",
        ComparativoCuentaPeriodoInformeView.as_view(),
        name="contabilidad-informe-comparativo-cuenta-periodo",
    ),
    path(
        "informe/comparativo-grupos-cuentas/",
        ComparativoGruposCuentasInformeView.as_view(),
        name="contabilidad-informe-comparativo-grupos-cuentas",
    ),
    path(
        "saldos/verificar/",
        VerificacionSaldosContablesView.as_view(),
        name="contabilidad-saldos-verificar",
    ),
    path(
        "informe/comparativo-cuentas-rango-periodos/",
        ComparativoCuentasRangoPeriodosInformeView.as_view(),
        name="contabilidad-informe-comparativo-cuentas-rango-periodos",
    ),
    path(
        "informe/certificado-retefuente/",
        CertificadoRetefuenteView.as_view(),
        name="contabilidad-informe-certificado-retefuente",
    ),
    path(
        "informe/certificado-reteica/",
        CertificadoReteicaView.as_view(),
        name="contabilidad-informe-certificado-reteica",
    ),
    path(
        "informe/compras-activo-fijo/",
        InformeComprasActivoFijoView.as_view(),
        name="contabilidad-informe-compras-activo-fijo",
    ),
    # ── Consultas DIAN ────────────────────────────────────────────────
    path(
        "consultas-dian/config/",
        ConsultasDianConfigView.as_view(),
        name="contabilidad-consultas-dian-config",
    ),
    path(
        "consultas-dian/cupo/",
        ConsultasDianCupoView.as_view(),
        name="contabilidad-consultas-dian-cupo",
    ),
    path(
        "consultas-dian/rut/",
        ConsultasDianRutView.as_view(),
        name="contabilidad-consultas-dian-rut",
    ),
    path(
        "consultas-dian/formularios/",
        ConsultasDianFormulariosView.as_view(),
        name="contabilidad-consultas-dian-formularios",
    ),
    path(
        "consultas-dian/recibopago/",
        ConsultasDianReciboPagoView.as_view(),
        name="contabilidad-consultas-dian-recibopago",
    ),
    path(
        "consultas-dian/renta/",
        ConsultasDianRentaView.as_view(),
        name="contabilidad-consultas-dian-renta",
    ),
    path(
        "consultas-dian/obligaciones/",
        ConsultasDianObligacionesView.as_view(),
        name="contabilidad-consultas-dian-obligaciones",
    ),
    path(
        "consultas-dian/vencimientos/",
        ConsultasDianVencimientosView.as_view(),
        name="contabilidad-consultas-dian-vencimientos",
    ),
    path(
        "contabilizar/",
        ConciliacionContabilizarView.as_view(),
        name="contabilidad-conciliacion-contabilizar",
    ),
    path(
        "auxiliar/",
        ConciliacionAuxiliarView.as_view(),
        name="contabilidad-conciliacion-auxiliar",
    ),
]
urlpatterns += router.urls
urlpatterns += [
    path("", include("ewoa.calendario_tributario.urls")),
]
