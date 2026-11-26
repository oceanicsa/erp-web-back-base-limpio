from django.urls import include, path
from rest_framework.routers import DefaultRouter

from ewoa.marketing.views.marketing import (
    BajaMarketingPublicView,
    CampanaMarketingDetailView,
    CampanaMarketingEjecutarView,
    CampanasMarketingView,
    CampanasResumenGlobalView,
    ConfiguracionMarketingView,
    CupoMarketingView,
    CuponViewSet,
    EjecutarCampaniasView,
    EnvioMarketingViewSet,
    EventoCampaniaMarketingViewSet,
    OptOutMarketingViewSet,
    PlantillaMensajeMarketingViewSet,
    ProgramaCuponVisitaViewSet,
    ReporteMarketingExportView,
    ReporteMarketingView,
    SegmentoMarketingViewSet,
    SesWebhookMarketingView,
    TrackingAperturaPublicView,
    TrackingClicPublicView,
    VisitaClienteViewSet,
)

app_name = "marketing"

crud_router = DefaultRouter()
crud_router.register(
    "programas-cupon", ProgramaCuponVisitaViewSet, basename="programas-cupon"
)
crud_router.register(
    "plantillas", PlantillaMensajeMarketingViewSet, basename="plantillas"
)
crud_router.register("segmentos", SegmentoMarketingViewSet, basename="segmentos")
crud_router.register("eventos", EventoCampaniaMarketingViewSet, basename="eventos")
crud_router.register("cupones", CuponViewSet, basename="cupones")
crud_router.register("visitas", VisitaClienteViewSet, basename="visitas")
crud_router.register("envios", EnvioMarketingViewSet, basename="envios")
crud_router.register("bajas", OptOutMarketingViewSet, basename="bajas")

urlpatterns = [
    path("configuracion/", ConfiguracionMarketingView.as_view(), name="configuracion"),
    path(
        "campanas/resumen-global/",
        CampanasResumenGlobalView.as_view(),
        name="campanas-resumen-global",
    ),
    path("campanas/", CampanasMarketingView.as_view(), name="campanas"),
    path(
        "campanas/<str:tipo>/",
        CampanaMarketingDetailView.as_view(),
        name="campana-detalle",
    ),
    path(
        "campanas/<str:tipo>/ejecutar/",
        CampanaMarketingEjecutarView.as_view(),
        name="campana-ejecutar",
    ),
    path("cupo/", CupoMarketingView.as_view(), name="cupo"),
    path("ejecutar/", EjecutarCampaniasView.as_view(), name="ejecutar"),
    path(
        "reportes/resumen/",
        ReporteMarketingView.as_view(),
        name="reportes-resumen",
    ),
    path(
        "reportes/export/",
        ReporteMarketingExportView.as_view(),
        name="reportes-export",
    ),
    path("public/baja/", BajaMarketingPublicView.as_view(), name="public-baja"),
    path(
        "public/o/<str:token>/",
        TrackingAperturaPublicView.as_view(),
        name="public-apertura",
    ),
    path(
        "public/r/<str:token>/",
        TrackingClicPublicView.as_view(),
        name="public-clic",
    ),
    path("webhooks/ses/", SesWebhookMarketingView.as_view(), name="webhook-ses"),
    path("", include(crud_router.urls)),
]
