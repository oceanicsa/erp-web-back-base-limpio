"""Rutas API del módulo nómina.

Prefijo global: /api/nomina/
"""

from django.conf import settings
from rest_framework.routers import DefaultRouter, SimpleRouter

from ewoa.nomina.views.catalogos import (
    CargoViewSet,
    DiaFestivoViewSet,
    EntidadNominaViewSet,
    NominaConceptoViewSet,
    NominaEmpresaConfigViewSet,
    RetiroMotivoViewSet,
    RiesgoArlViewSet,
    SubTipoCotizanteViewSet,
    TablaRangoLeyViewSet,
    TipoContratoViewSet,
    TipoCotizanteViewSet,
    TipoNominaViewSet,
    ValorLeyViewSet,
)
from ewoa.nomina.views.contrato import ContratoEmpleadoViewSet
from ewoa.nomina.views.deducciones import (
    CostoEmpleadorViewSet,
    EmbargoViewSet,
    PrestamoViewSet,
)
from ewoa.nomina.views.dotacion import DotacionViewSet
from ewoa.nomina.views.empleado import EmpleadoViewSet
from ewoa.nomina.views.informes import ArchivoBancarioViewSet, InformeViewSet
from ewoa.nomina.views.liquidacion import LiquidacionViewSet
from ewoa.nomina.views.liquidacion_contrato import LiquidacionContratoViewSet
from ewoa.nomina.views.nomina_electronica import NominaEnvioElectronicoViewSet
from ewoa.nomina.views.novedad import NominaNovedadViewSet
from ewoa.nomina.views.pila import (
    NovedadPilaViewSet,
    PilaViewSet,
    TipoNovedadPilaViewSet,
)
from ewoa.nomina.views.provisiones import ProvisionViewSet
from ewoa.nomina.views.sueldo import SueldoEmpleadoViewSet
from ewoa.nomina.views.vacacion import VacacionViewSet

app_name = "nomina"

if settings.DEBUG:
    router = DefaultRouter()
else:
    router = SimpleRouter()

router.register("empleados", EmpleadoViewSet, basename="nomina-empleados")
router.register("contratos", ContratoEmpleadoViewSet, basename="nomina-contratos")
router.register("sueldos", SueldoEmpleadoViewSet, basename="nomina-sueldos")
router.register("retiro-motivos", RetiroMotivoViewSet, basename="nomina-retiro-motivos")
router.register("tipos-nomina", TipoNominaViewSet, basename="nomina-tipos-nomina")
router.register("tipos-contrato", TipoContratoViewSet, basename="nomina-tipos-contrato")
router.register(
    "tipos-cotizante", TipoCotizanteViewSet, basename="nomina-tipos-cotizante"
)
router.register(
    "sub-tipos-cotizante",
    SubTipoCotizanteViewSet,
    basename="nomina-sub-tipos-cotizante",
)
router.register("entidades", EntidadNominaViewSet, basename="nomina-entidades")
router.register("riesgos-arl", RiesgoArlViewSet, basename="nomina-riesgos-arl")
router.register("cargos", CargoViewSet, basename="nomina-cargos")
router.register("valores-ley", ValorLeyViewSet, basename="nomina-valores-ley")
router.register("festivos", DiaFestivoViewSet, basename="nomina-festivos")
router.register("rangos-ley", TablaRangoLeyViewSet, basename="nomina-rangos-ley")
router.register("conceptos", NominaConceptoViewSet, basename="nomina-conceptos")
router.register("novedades", NominaNovedadViewSet, basename="nomina-novedades")
router.register(
    "config-empresa", NominaEmpresaConfigViewSet, basename="nomina-config-empresa"
)
router.register("liquidaciones", LiquidacionViewSet, basename="nomina-liquidaciones")
router.register(
    "envio-electronico",
    NominaEnvioElectronicoViewSet,
    basename="nomina-envio-electronico",
)
router.register(
    "tipos-novedad-pila",
    TipoNovedadPilaViewSet,
    basename="nomina-tipos-novedad-pila",
)
router.register("novedades-pila", NovedadPilaViewSet, basename="nomina-novedades-pila")
router.register("pila", PilaViewSet, basename="nomina-pila")
router.register("prestamos", PrestamoViewSet, basename="nomina-prestamos")
router.register("embargos", EmbargoViewSet, basename="nomina-embargos")
router.register(
    "costo-empleador", CostoEmpleadorViewSet, basename="nomina-costo-empleador"
)
router.register("provisiones", ProvisionViewSet, basename="nomina-provisiones")
router.register("informes", InformeViewSet, basename="nomina-informes")
router.register(
    "archivo-bancario",
    ArchivoBancarioViewSet,
    basename="nomina-archivo-bancario",
)
router.register("dotacion", DotacionViewSet, basename="nomina-dotacion")
router.register(
    "liquidacion-contrato",
    LiquidacionContratoViewSet,
    basename="nomina-liquidacion-contrato",
)
router.register("vacaciones", VacacionViewSet, basename="nomina-vacaciones")

urlpatterns = router.urls
