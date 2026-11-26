from django.urls import include, path
from rest_framework.routers import DefaultRouter

# Importaciones de ViewSets de Pais
from ewoa.common.views.actividad_economica import ActividadEconomicaViewSet
from ewoa.common.views.centro_costo import CentroDeCostoViewSet
from ewoa.common.views.domiciliario import DomiciliarioViewSet
from ewoa.common.views.pais import CiudadViewSet, PaisViewSet, RegionViewSet
from ewoa.common.views.parametrizacion_dashboard import ParametrizacionDashboardView

# Importaciones de ViewSets de Tercero
from ewoa.common.views.periodo import PeriodoViewSet
from ewoa.common.views.regimen import RegimenViewSet
from ewoa.common.views.tercero import (
    DianResponsabilidadViewSet,
    DianTipoDeImpuestoViewSet,
    EtiquetaViewSet,
    NomenclaturaDireccionesDianViewSet,
    TerceroDatoViewSet,
    TerceroDireccionDespachoViewSet,
    TerceroEmailViewSet,
    TerceroResponsabilidadDianViewSet,
    TerceroTelefonoViewSet,
    TerceroTipoDeImpuestoDianViewSet,
    TerceroViewSet,
    TipoDeIdentificacionViewSet,
    TipoTerceroViewSet,
)
from ewoa.common.views.tercero_contrato import TerceroContratoViewSet
from ewoa.common.views.vendedor import VendedorViewSet
from ewoa.core.views.planes import (
    AdicionalesEnvioCupoView,
    BodegasPlanUsoView,
    FoliosDisponiblesListView,
    UsuariosPlanUsoView,
)
from ewoa.cxc.views.catalogos_cxc import BancoCajaViewSet, CuentaBancariaCajaViewSet
from ewoa.inventory.views.forma_pago import FormaDePagoViewSet

app_name = "common"

# Router para ViewSets de solo lectura
read_router = DefaultRouter()

# Router para ViewSets de CRUD completo
crud_router = DefaultRouter()

# Registros de CRUD (ordenados alfabéticamente)
crud_router.register("ciudades", CiudadViewSet, basename="ciudad")
crud_router.register("paises", PaisViewSet, basename="paises")
crud_router.register("periodo", PeriodoViewSet, basename="periodo")
crud_router.register("regimen-fiscal", RegimenViewSet, basename="regimen-fiscal")
crud_router.register("tercero", TerceroViewSet, basename="tercero")
crud_router.register(
    "tipos-identificacion",
    TipoDeIdentificacionViewSet,
    basename="tipos-identificacion",
)
crud_router.register("tipo-tercero", TipoTerceroViewSet, basename="tipo-tercero")
crud_router.register("regiones", RegionViewSet, basename="regiones")
crud_router.register("bancos", BancoCajaViewSet, basename="bancos")
crud_router.register(
    "cuentas-bancarias",
    CuentaBancariaCajaViewSet,
    basename="cuentas-bancarias",
)

# Registros de solo lectura (ordenados alfabéticamente)
crud_router.register("vendedores", VendedorViewSet, basename="vendedores")
crud_router.register("domiciliarios", DomiciliarioViewSet, basename="domiciliarios")
crud_router.register(
    "actividad-economica", ActividadEconomicaViewSet, basename="actividad-economica"
)
crud_router.register(
    "centro-de-costo", CentroDeCostoViewSet, basename="centro-de-costo"
)
crud_router.register("formas-pago", FormaDePagoViewSet, basename="formas-pago")
crud_router.register(
    "tercero-telefono", TerceroTelefonoViewSet, basename="tercero-telefono"
)
crud_router.register("tercero-email", TerceroEmailViewSet, basename="tercero-email")
crud_router.register(
    "tercero-direccion-despacho",
    TerceroDireccionDespachoViewSet,
    basename="tercero-direccion-despacho",
)
crud_router.register("tercero-dato", TerceroDatoViewSet, basename="tercero-dato")
crud_router.register(
    "tipos-impuesto-dian", DianTipoDeImpuestoViewSet, basename="tipos-impuesto-dian"
)
crud_router.register(
    "dian-responsabilidad", DianResponsabilidadViewSet, basename="dian-responsabilidad"
)
crud_router.register(
    "tercero-responsabilidad-dian",
    TerceroResponsabilidadDianViewSet,
    basename="tercero-responsabilidad-dian",
)
crud_router.register(
    "tercero-tipo-de-impuesto-dian",
    TerceroTipoDeImpuestoDianViewSet,
    basename="tercero-tipo-de-impuesto-dian",
)
crud_router.register("etiqueta", EtiquetaViewSet, basename="etiqueta")
crud_router.register(
    "terceros/(?P<tercero_pk>[^/.]+)/contratos",
    TerceroContratoViewSet,
    basename="tercero-contrato",
)
crud_router.register(
    "nomenclatura-direcciones",
    NomenclaturaDireccionesDianViewSet,
    basename="nomenclatura-direcciones",
)


urlpatterns = [
    # Rutas de solo lectura
    path("read/", include(read_router.urls)),
    # Rutas completas (CRUD)
    path("", include(crud_router.urls)),
    path(
        "folios-disponibles/",
        FoliosDisponiblesListView.as_view(),
        name="folios-disponibles",
    ),
    path(
        "adicionales-envio-cupo/",
        AdicionalesEnvioCupoView.as_view(),
        name="adicionales-envio-cupo",
    ),
    path("usuarios-plan-uso/", UsuariosPlanUsoView.as_view(), name="usuarios-plan-uso"),
    path("bodegas-plan-uso/", BodegasPlanUsoView.as_view(), name="bodegas-plan-uso"),
    path(
        "parametrizacion-dashboard/",
        ParametrizacionDashboardView.as_view(),
        name="parametrizacion-dashboard",
    ),
]
