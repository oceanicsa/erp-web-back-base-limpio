from django.urls import include, path
from rest_framework.routers import DefaultRouter

from ewoa.informes_personalizables.views.catalogo import (
    CatalogoInformesPersonalizablesView,
    PreviewPdfInformeView,
)
from ewoa.informes_personalizables.views.estructura_informe import (
    EstructuraInformeViewSet,
)

app_name = "informes_personalizables"

router = DefaultRouter()
router.register("estructuras", EstructuraInformeViewSet, basename="estructuras")

urlpatterns = [
    path("catalogo/", CatalogoInformesPersonalizablesView.as_view(), name="catalogo"),
    path("preview-pdf/", PreviewPdfInformeView.as_view(), name="preview-pdf"),
    path("", include(router.urls)),
]
