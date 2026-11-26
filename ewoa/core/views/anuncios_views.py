"""Anuncios publicados por el admin, vistos con la sesión del ERP."""

import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.anuncios_admin_client import (
    AnuncioNoEncontrado,
    AnunciosAdminNoDisponible,
    listar_anuncios_pendientes,
    marcar_anuncio_visto,
)

logger = logging.getLogger(__name__)


def _empresa_id(user):
    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        return None
    return int(empresa_id)


class AnunciosPendientesView(APIView):
    """GET /api/anuncios/pendientes/ — cola del usuario y su empresa activa."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa_id = _empresa_id(request.user)
        if empresa_id is None:
            return Response([])
        try:
            data = listar_anuncios_pendientes(request.user.id, empresa_id)
        except AnunciosAdminNoDisponible:
            logger.exception("[Anuncios] No se pudo consultar la cola")
            return Response(
                {"detail": "No se pudieron cargar los anuncios."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(data)


class AnuncioVistoView(APIView):
    """POST /api/anuncios/<id>/visto/ — ignora user_id y empresa_id del body."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        empresa_id = _empresa_id(request.user)
        if empresa_id is None:
            return Response(
                {"detail": "No hay empresa activa."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data = marcar_anuncio_visto(pk, request.user.id, empresa_id)
        except AnuncioNoEncontrado:
            return Response(
                {"detail": "Anuncio no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except AnunciosAdminNoDisponible:
            logger.exception("[Anuncios] No se pudo registrar la vista")
            return Response(
                {"detail": "No se pudo registrar la visualización."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(data)
