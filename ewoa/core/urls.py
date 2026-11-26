from django.urls import include, path
from rest_framework.routers import DefaultRouter

# Importaciones de ViewSets
from ewoa.core.views.concepto import ConceptoReadViewSet, ConceptoViewSet
from ewoa.core.views.condicion_pago import CondicionPagoViewSet
from ewoa.core.views.configuracion_general import ConfiguracionGeneralViewSet
from ewoa.core.views.disenio import DisenioReadViewSet, DisenioViewSet
from ewoa.core.views.suscriptor import (
    SuscriptorContactoViewSet,
    SuscriptorEmpresaViewSet,
    SuscriptorRestriccionViewSet,
    SuscriptorViewSet,
)
from ewoa.core.views.unidad_negocio import UnidadDeNegocioViewSet

app_name = "core"

read_router = DefaultRouter()
read_router.register("concepto", ConceptoReadViewSet, basename="concepto-read")
read_router.register("disenio", DisenioReadViewSet, basename="disenio-read")


crud_router = DefaultRouter()
crud_router.register("concepto", ConceptoViewSet, basename="concepto")
crud_router.register(
    "condicion-de-pago", CondicionPagoViewSet, basename="condicion-de-pago"
)
crud_router.register(
    "configuracion-general", ConfiguracionGeneralViewSet, basename="configuracion"
)
crud_router.register("disenio", DisenioViewSet, basename="disenio")

crud_router.register("suscriptor", SuscriptorViewSet, basename="suscriptor")
crud_router.register(
    "suscriptor-contacto", SuscriptorContactoViewSet, basename="suscriptor-contacto"
)
crud_router.register(
    "suscriptor-empresa", SuscriptorEmpresaViewSet, basename="suscriptor-empresa"
)
crud_router.register(
    "suscriptor_restriccion",
    SuscriptorRestriccionViewSet,
    basename="suscriptor-restriccion",
)
crud_router.register(
    "unidad-de-negocio", UnidadDeNegocioViewSet, basename="unidad-de-negocio"
)

urlpatterns = [
    # Rutas de solo lectura
    path("read/", include(read_router.urls)),
    # Rutas completas (CRUD)
    path("", include(crud_router.urls)),
]
