"""
Consulta DIAN pública (token + empresa fija en settings).
"""

from __future__ import annotations

import re
import secrets

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.models.tercero import TipoDeIdentificacion
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.services.consulta_datos_tercero_admin_service import (
    ConsultaDatosTerceroAdminError,
    consultar_datos_tercero_sync_admin,
)

_CODIGO_NIT = "31"
_CODIGO_CEDULA = "13"


def _token_publico_configurado() -> str:
    return (getattr(settings, "CONSULTA_DIAN_PUBLIC_TOKEN", "") or "").strip()


def _empresa_id_publico() -> int:
    return int(getattr(settings, "CONSULTA_DIAN_PUBLIC_EMPRESA_ID", 15) or 15)


def _token_publico_valido(token: str) -> bool:
    expected = _token_publico_configurado()
    if not expected:
        return False
    return secrets.compare_digest(expected, (token or "").strip())


def _solo_digitos_numero(numero: str) -> str:
    texto = str(numero or "")
    if "-" in texto:
        texto = texto.split("-", 1)[0]
    return re.sub(r"\D", "", texto)[:10]


def _sugerir_codigo_dian(numero: str) -> str:
    digitos = _solo_digitos_numero(numero)
    if len(digitos) == 9 and digitos[0] in ("8", "9"):
        return _CODIGO_NIT
    return _CODIGO_CEDULA


def _resolver_tipo_uuid(
    empresa_id: int,
    numero: str,
    *,
    tipo_uuid: str | None = None,
    codigo_dian: str | None = None,
) -> str:
    if tipo_uuid:
        return str(tipo_uuid).strip()
    db_name = get_company_db_name(empresa_id)
    if not db_name:
        raise ConsultaDatosTerceroAdminError(
            "empresa", f"No hay BD tenant para empresa {empresa_id}."
        )
    codigo = (codigo_dian or "").strip() or _sugerir_codigo_dian(numero)
    tipo = (
        TipoDeIdentificacion.objects.using(db_name)
        .filter(codigo_dian=codigo)
        .only("uuid")
        .first()
    )
    if tipo is None:
        raise ConsultaDatosTerceroAdminError(
            "tipo_identificacion",
            "Tipo de identificación no encontrado.",
        )
    return str(tipo.uuid)


class ConsultaDianPublicView(APIView):
    """
    POST /api/public/consulta-dian/<token>/ (numero + tipo opcional).
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, token: str):
        if not _token_publico_configurado():
            return Response(
                {"detail": "Servicio no configurado."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if not _token_publico_valido(token):
            return Response(
                {"detail": "Token inválido."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        payload = request.data if isinstance(request.data, dict) else {}
        numero = _solo_digitos_numero(payload.get("numero") or "")
        if not numero:
            return Response(
                {"detail": "numero es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        empresa_id = _empresa_id_publico()
        codigo = (payload.get("tipo_identificacion_codigo_dian") or "").strip() or None
        tipo_uuid_raw = payload.get("tipo_identificacion_uuid")
        tipo_uuid = str(tipo_uuid_raw).strip() if tipo_uuid_raw else None

        try:
            tipo_uuid_resuelto = _resolver_tipo_uuid(
                empresa_id,
                numero,
                tipo_uuid=tipo_uuid,
                codigo_dian=codigo,
            )
            resultado = consultar_datos_tercero_sync_admin(
                empresa_id, numero, tipo_uuid_resuelto
            )
        except ConsultaDatosTerceroAdminError as exc:
            return Response(
                {
                    "success": False,
                    "message": exc.mensaje,
                    "etapa": exc.etapa,
                    "data": {},
                },
                status=status.HTTP_200_OK,
            )

        datos = resultado.get("datos_tercero") or {}
        if not datos:
            return Response(
                {
                    "success": False,
                    "message": "No encontramos datos en la DIAN.",
                    "data": {},
                },
                status=status.HTTP_200_OK,
            )
        return Response(
            {
                "success": True,
                "message": "Datos encontrados en la DIAN.",
                "data": datos,
            },
            status=status.HTTP_200_OK,
        )
