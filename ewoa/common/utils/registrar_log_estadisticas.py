from rest_framework import viewsets

from ewoa.users.models import LogEstadisticaFuncionalidad


def registrar_log_estadisticas(vista: viewsets.ModelViewSet):
    if not hasattr(vista, "_logged_this_request"):
        LogEstadisticaFuncionalidad.sumar_contador(vista.request)
        vista._logged_this_request = True
