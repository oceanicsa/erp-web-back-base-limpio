"""Servicios — consulta de formatos información exógena DIAN (tenant ERP)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.errors.errores_exogena_formato import (
    ExogenaFormatoNoEncontradoError,
    ExogenaFormatoPermissionError,
)
from ewoa.contabilidad.models.dian_exogena import DianExogenaFormato
from ewoa.contabilidad.serializers.dian_exogena_formato import (
    DianExogenaFormatoSerializer,
)


class DianExogenaFormatoService:
    @staticmethod
    def _validar_permiso_consulta(user: AbstractUser | None) -> None:
        if user is None or not user.has_perm("contabilidad.view_dianexogenaformato"):
            raise ExogenaFormatoPermissionError()

    @staticmethod
    def _serializar(registro: DianExogenaFormato) -> dict[str, Any]:
        return DianExogenaFormatoSerializer(registro).data

    @staticmethod
    def listar(user: AbstractUser) -> dict[str, Any]:
        DianExogenaFormatoService._validar_permiso_consulta(user)
        registros = DianExogenaFormato.objects.all().order_by("formato")
        return {
            "message": "Formatos de información exógena",
            "data": DianExogenaFormatoSerializer(registros, many=True).data,
        }

    @staticmethod
    def obtener_por_id(user: AbstractUser, registro_id: int) -> dict[str, Any]:
        DianExogenaFormatoService._validar_permiso_consulta(user)
        try:
            registro = DianExogenaFormato.objects.get(pk=registro_id)
        except DianExogenaFormato.DoesNotExist as exc:
            raise ExogenaFormatoNoEncontradoError() from exc
        return {
            "message": "Formato de información exógena",
            "data": DianExogenaFormatoService._serializar(registro),
        }
