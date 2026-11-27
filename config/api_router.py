from django.conf import settings
from django.db import transaction
from django.urls import include, path
from rest_framework.routers import DefaultRouter, SimpleRouter

from ewoa.audit.api.views import BitacoraViewSet
from ewoa.common.views.common import TablaGenericaViewSet
from ewoa.common.views.version import VersionViewSet
from ewoa.core.views.deployment_profile import DeploymentProfileView
from ewoa.core.views.habilitacion_dian import (
    ConfigurarSetPruebasView,
    ConsultarResolucionesView,
    CrearResolucionView,
    CredencialDianHabilitacionView,
    EstadoWizardView,
    ExtraerResolucionPdfView,
    GuardarResolucionManualView,
    SoftwareOceanicView,
    SolicitarCertificadoCamerfirmaView,
)
from ewoa.core.views.parametrizacion_agente import (
    ParametrizacionAgenteConfirmarView,
    ParametrizacionAgenteFinalizarView,
    ParametrizacionAgenteMensajeView,
    ParametrizacionAgenteSesionView,
)
from ewoa.core.views.parametrizacion_inicial import (
    ParametrizacionDatosGeneralesView,
    ParametrizacionFacturacionElectronicaView,
    ParametrizacionManejoBolsaView,
    ParametrizacionManejoDomicilioView,
    ParametrizacionManejoInventarioView,
    ParametrizacionManejoPropinaView,
    ParametrizacionPlazoCreditoView,
    ParametrizacionProcesoDiarioView,
    ParametrizacionResponsableIncView,
    ParametrizacionResponsableIvaView,
    ParametrizacionTarifasProductoPorDefectoView,
)
from ewoa.inventory.views.faclatam import (
    ConfiguracionInicialFaclatamView,
    ConfigurarEmpresaFaclatamView,
    ConfigurarEnvironmentFaclatamView,
    ConfigurarSoftwareFaclatamView,
    ConfirmarSetPruebasHabilitacionFaclatamView,
    ConsultarCrearResolucionesDianView,
    FaclatamCallbackView,
    PruebasHabilitacionFaclatamView,
)
from ewoa.users.api.diploma_primer_mes_views import DiplomaPrimerMesViewSet
from ewoa.users.api.erp_login_aviso_views import ErpLoginMantenimientoAvisoView
from ewoa.users.api.logro_views import LogroOceanicViewSet
from ewoa.users.api.oceanic_wrapped_views import OceanicWrappedViewSet
from ewoa.users.api.preferencia_ui_views import UsuarioPreferenciaUiViewSet
from ewoa.users.api.proposito_semanal_views import PropositoSemanalViewSet
from ewoa.users.api.tutorial_progress_views import TutorialProgresoViewSet
from ewoa.users.api.views import (
    AllUsersViewSet,
    GetCSRFToken,
    GoogleLoginView,
    GroupViewSet,
    InfoEmpresaUsuarioView,
    LogAccesoViewSet,
    LogEstadisticaFuncionalidadViewSet,
    LoginView,
    LogoutView,
    PermissionViewSet,
    ResetPasswordViewSet,
    SwitchCompanyView,
    UserViewSet,
    UsuarioFavoritoViewSet,
)

if settings.DEBUG:
    router = DefaultRouter()
else:
    router = SimpleRouter()

# Registros alfabéticos
router.register("all_users", AllUsersViewSet, basename="all_users")
router.register("bitacora", BitacoraViewSet, basename="bitacora")
router.register("groups_permissions", GroupViewSet, basename="groups_permissions")
router.register("permissions", PermissionViewSet, basename="permissions")
router.register("tabla_generica", TablaGenericaViewSet, basename="tabla_generica")
router.register("users", UserViewSet, basename="user")
router.register(
    "usuarios_favoritos", UsuarioFavoritoViewSet, basename="usuarios_favoritos"
)
router.register(
    "log_acceso",
    LogAccesoViewSet,
    basename="log_acceso",
)
router.register(
    "tutorial-progreso", TutorialProgresoViewSet, basename="tutorial_progreso"
)
router.register(
    "preferencias-ui", UsuarioPreferenciaUiViewSet, basename="preferencias_ui"
)
router.register("logros-oceanic", LogroOceanicViewSet, basename="logros_oceanic")
router.register(
    "proposito-semanal", PropositoSemanalViewSet, basename="proposito_semanal"
)
router.register("oceanic-wrapped", OceanicWrappedViewSet, basename="oceanic_wrapped")
router.register(
    "diploma-primer-mes", DiplomaPrimerMesViewSet, basename="diploma_primer_mes"
)
router.register(
    "log_estadistica_funcionalidad",
    LogEstadisticaFuncionalidadViewSet,
    basename="log_estadistica_funcionalidad",
)
router.register("version", VersionViewSet, basename="version")

app_name = "api"

urlpatterns = [
    path(
        "deployment-profile/",
        DeploymentProfileView.as_view(),
        name="deployment-profile",
    ),
    path("auth/login/", LoginView.as_view()),
    path("auth/logout/", LogoutView.as_view()),
    path(
        "auth/switch-company/",
        transaction.non_atomic_requests(using="default")(SwitchCompanyView.as_view()),
    ),
    path("auth/google-login/", GoogleLoginView.as_view()),
    path("auth/csrf/", GetCSRFToken.as_view()),
    path(
        "auth/mantenimiento-aviso/",
        ErpLoginMantenimientoAvisoView.as_view(),
        name="auth-mantenimiento-aviso",
    ),
    path("info-empresa-usuario/", InfoEmpresaUsuarioView.as_view()),
    path("utils/", include("ewoa.utils.health_urls", namespace="health")),
    # Endpoint de prueba para notificaciones WebSocket (solo en DEBUG/testing)
    path("notificaciones/", include("ewoa.core.urls_notificaciones")),
    # Incluir todas las rutas de core (tablas principales)
    path("tablas/", include("ewoa.core.urls")),
    # Incluir todas las rutas de inventory
    path("inventario/", include("ewoa.inventory.urls")),
    # Incluir todas las rutas de common
    path("general/", include("ewoa.common.urls")),
    # Incluir rutas POS (KDS, etc.)
    path("pos/", include("ewoa.pos.urls")),
    path("qr/", include("ewoa.pos_qr.urls")),
    path("facturacion-qr/", include("ewoa.facturacion_qr.urls")),
    path("public/facturacion-qr/", include("ewoa.facturacion_qr.urls_public")),
    path("public/qr/", include("ewoa.pos_qr.urls_public")),
    path("agenda/", include("ewoa.agenda.urls")),
    path("public/agenda/", include("ewoa.agenda.urls_public")),
    path(
        "public/consulta-dian/",
        include("ewoa.core.urls_public_consulta_dian"),
    ),
    path("contabilidad/", include("ewoa.contabilidad.urls")),
    path("nomina/", include("ewoa.nomina.urls")),
    path("cxc/", include("ewoa.cxc.urls")),
    path("cxp/", include("ewoa.cxp.urls")),
    path("informes-personalizables/", include("ewoa.informes_personalizables.urls")),
    path("ia/", include("ewoa.ia.urls")),
    path("soporte-ia/", include("ewoa.soporte_ia.urls")),
    path("woocommerce/", include("ewoa.woocommerce.urls")),
    path("ecommerce/", include("ewoa.woocommerce.urls")),
    path("integraciones/", include("ewoa.integraciones.urls")),
    # Habilitación DIAN (flujo: frontend → Django → RPA)
    # Certificado subir está en inventario:
    # inventario/habilitacion-dian/certificado/subir/
    path(
        "habilitacion-dian/certificado/solicitar-camerfirma/",
        SolicitarCertificadoCamerfirmaView.as_view(),
        name="habilitacion-dian-certificado-camerfirma",
    ),
    path(
        "habilitacion-dian/resoluciones/solicitar/",
        ConsultarResolucionesView.as_view(),
        name="habilitacion-dian-resoluciones-solicitar",
    ),
    path(
        "habilitacion-dian/resoluciones/crear/",
        CrearResolucionView.as_view(),
        name="habilitacion-dian-resoluciones-crear",
    ),
    path(
        "habilitacion-dian/resoluciones/guardar-manual/",
        GuardarResolucionManualView.as_view(),
        name="habilitacion-dian-resoluciones-guardar-manual",
    ),
    path(
        "habilitacion-dian/resoluciones/extraer-pdf/",
        ExtraerResolucionPdfView.as_view(),
        name="habilitacion-dian-resoluciones-extraer-pdf",
    ),
    path(
        "habilitacion-dian/resoluciones/credenciales/",
        CredencialDianHabilitacionView.as_view(),
        name="habilitacion-dian-resoluciones-credenciales",
    ),
    path(
        "habilitacion-dian/estado/",
        EstadoWizardView.as_view(),
        name="habilitacion-dian-estado",
    ),
    path(
        "habilitacion-dian/software-oceanic/",
        SoftwareOceanicView.as_view(),
        name="habilitacion-dian-software-oceanic",
    ),
    path(
        "habilitacion-dian/pruebas/configurar-set/",
        ConfigurarSetPruebasView.as_view(),
        name="habilitacion-dian-pruebas-configurar-set",
    ),
    # Callback de Faclatam (sin autenticación, solo token)
    path(
        "faclatam/callback/", FaclatamCallbackView.as_view(), name="faclatam-callback"
    ),
    # Configurar empresa desde Faclatam (Anexo 1): construye JSON; solo autenticado
    path(
        "faclatam/configurar-empresa/",
        ConfigurarEmpresaFaclatamView.as_view(),
        name="faclatam-configurar-empresa",
    ),
    # Configurar software en Faclatam (Factura, Eq. POS, Doc. Soporte)
    path(
        "faclatam/configurar-software/",
        ConfigurarSoftwareFaclatamView.as_view(),
        name="faclatam-configurar-software",
    ),
    # Configurar environment en Faclatam
    # (config/environment, PUT; payload type_environment_id)
    path(
        "faclatam/configurar-environment/",
        ConfigurarEnvironmentFaclatamView.as_view(),
        name="faclatam-configurar-environment",
    ),
    # Configuración inicial Faclatam: empresa + 3 software + 3 resoluciones
    # (+ certificado opcional en body)
    path(
        "faclatam/configuracion-inicial/",
        ConfiguracionInicialFaclatamView.as_view(),
        name="faclatam-configuracion-inicial",
    ),
    # Consultar resoluciones DIAN y opcionalmente solicitar nueva
    # (encola numbering-range; callback igual)
    path(
        "faclatam/consultar-crear-resoluciones-dian/",
        ConsultarCrearResolucionesDianView.as_view(),
        name="faclatam-consultar-crear-resoluciones-dian",
    ),
    # Pruebas de habilitación: POST sin body; envía a cola con endpoint invoice
    path(
        "faclatam/pruebas-habilitacion/",
        PruebasHabilitacionFaclatamView.as_view(),
        name="faclatam-pruebas-habilitacion",
    ),
    path(
        "faclatam/pruebas-habilitacion/confirmar-set/",
        ConfirmarSetPruebasHabilitacionFaclatamView.as_view(),
        name="faclatam-pruebas-habilitacion-confirmar-set",
    ),
    # Wizard parametrización inicial (pasos 1–6)
    path(
        "parametrizacion-inicial/datos-generales/",
        ParametrizacionDatosGeneralesView.as_view(),
        name="parametrizacion-datos-generales",
    ),
    path(
        "parametrizacion-inicial/responsable-iva/",
        ParametrizacionResponsableIvaView.as_view(),
        name="parametrizacion-responsable-iva",
    ),
    path(
        "parametrizacion-inicial/responsable-inc/",
        ParametrizacionResponsableIncView.as_view(),
        name="parametrizacion-responsable-inc",
    ),
    path(
        "parametrizacion-inicial/facturacion-electronica/",
        ParametrizacionFacturacionElectronicaView.as_view(),
        name="parametrizacion-facturacion-electronica",
    ),
    path(
        "parametrizacion-inicial/manejo-inventario/",
        ParametrizacionManejoInventarioView.as_view(),
        name="parametrizacion-manejo-inventario",
    ),
    path(
        "parametrizacion-inicial/manejo-propina/",
        ParametrizacionManejoPropinaView.as_view(),
        name="parametrizacion-manejo-propina",
    ),
    path(
        "parametrizacion-inicial/manejo-bolsa/",
        ParametrizacionManejoBolsaView.as_view(),
        name="parametrizacion-manejo-bolsa",
    ),
    path(
        "parametrizacion-inicial/manejo-domicilio/",
        ParametrizacionManejoDomicilioView.as_view(),
        name="parametrizacion-manejo-domicilio",
    ),
    path(
        "parametrizacion-inicial/proceso-diario/",
        ParametrizacionProcesoDiarioView.as_view(),
        name="parametrizacion-proceso-diario",
    ),
    path(
        "parametrizacion-inicial/tarifas-producto-por-defecto/",
        ParametrizacionTarifasProductoPorDefectoView.as_view(),
        name="parametrizacion-tarifas-producto-por-defecto",
    ),
    path(
        "parametrizacion-inicial/plazo-credito/",
        ParametrizacionPlazoCreditoView.as_view(),
        name="parametrizacion-plazo-credito",
    ),
    path(
        "parametrizacion-inicial/agente/sesion/",
        ParametrizacionAgenteSesionView.as_view(),
        name="parametrizacion-agente-sesion",
    ),
    path(
        "parametrizacion-inicial/agente/mensajes/",
        ParametrizacionAgenteMensajeView.as_view(),
        name="parametrizacion-agente-mensajes",
    ),
    path(
        "parametrizacion-inicial/agente/confirmar/",
        ParametrizacionAgenteConfirmarView.as_view(),
        name="parametrizacion-agente-confirmar",
    ),
    path(
        "parametrizacion-inicial/agente/finalizar/",
        ParametrizacionAgenteFinalizarView.as_view(),
        name="parametrizacion-agente-finalizar",
    ),
]

router.register("auth", ResetPasswordViewSet, basename="auth")

urlpatterns += router.urls
