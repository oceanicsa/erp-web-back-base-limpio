from django.urls import path

from ewoa.core.views.consulta_dian_public_views import ConsultaDianPublicView

urlpatterns = [
    path(
        "<str:token>/",
        ConsultaDianPublicView.as_view(),
        name="public-consulta-dian",
    ),
]
