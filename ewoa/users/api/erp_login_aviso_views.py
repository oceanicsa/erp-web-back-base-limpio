"""
Aviso de mantenimiento en pantalla de login (público).
"""

from __future__ import annotations

from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.erp_plataforma_acceso_service import obtener_aviso_reingreso
from ewoa.utils.request_language import language_code_from_request


class ErpLoginMantenimientoAvisoView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        lang = language_code_from_request(request)
        return Response(obtener_aviso_reingreso(lang), status=200)
