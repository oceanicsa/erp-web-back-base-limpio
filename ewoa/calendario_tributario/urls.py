"""
Rutas bajo /api/contabilidad/ (incluidas desde contabilidad.urls).
"""

from rest_framework.routers import DefaultRouter

from ewoa.calendario_tributario.api.views import CalendarioTributarioConsultaViewSet

router = DefaultRouter()
router.register(
    "calendario-tributario",
    CalendarioTributarioConsultaViewSet,
    basename="contabilidad-calendario-tributario",
)

urlpatterns = router.urls
