"""Servicio CRUD de consecutivo de notas crédito CxP."""

from __future__ import annotations

from typing import Dict

from django.db import IntegrityError
from rest_framework.exceptions import ValidationError

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import ConsecutivoNotaCreditoCxp
from ewoa.cxp.serializers import ConsecutivoNotaCreditoCxpSerializer
from ewoa.inventory.models.bodega import Bodega


class ConsecutivoNotaCreditoCxpService:
    @staticmethod
    def _validate_permissions(user, action: str) -> None:
        permission = f"cxp.{action}_consecutivonotacreditocxp"
        if not user or not user.is_authenticated or not user.has_perm(permission):
            raise CxpError(
                code="CXPCONNC_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="consecutivo_nota_credito",
                status_code=403,
            )

    @staticmethod
    def _validar_bodega(bodega_id) -> Bodega:
        if not bodega_id:
            raise CxpError(
                code="CXPCONNC_006",
                message="El campo bodega es requerido.",
                solution="Seleccione una bodega válida.",
                field="bodega",
            )
        bodega = Bodega.objects.filter(id=bodega_id).first()
        if not bodega:
            raise CxpError(
                code="BOD_003",
                message="Bodega no existe.",
                solution="Verifique la bodega seleccionada.",
                field="bodega",
            )
        if not getattr(bodega, "activo", False):
            raise CxpError(
                code="BOD_007",
                message="Bodega inactiva.",
                solution="Seleccione una bodega activa.",
                field="bodega",
            )
        return bodega

    @staticmethod
    def _validar_consecutivo(consecutivo) -> int:
        try:
            value = int(consecutivo)
        except (TypeError, ValueError):
            value = None
        if value is None or value < 0:
            raise CxpError(
                code="CXPCONNC_006",
                message="El consecutivo debe ser entero mayor o igual a 0.",
                solution="Ingrese un consecutivo válido.",
                field="consecutivo",
            )
        return value

    @classmethod
    def create(cls, user, serializer) -> Dict:
        cls._validate_permissions(user, "add")
        data = serializer.initial_data
        cls._validar_bodega(data.get("bodega"))
        cls._validar_consecutivo(data.get("consecutivo"))
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as exc:
            if "bodega" in getattr(exc, "detail", {}):
                raise CxpError(
                    code="CXPCONNC_002",
                    message="Bodega ya registra consecutivo.",
                    solution="Edite el consecutivo existente para esta bodega.",
                    field="bodega",
                ) from exc
            raise
        try:
            obj = serializer.save()
        except IntegrityError as exc:
            raise CxpError(
                code="CXPCONNC_002",
                message="Bodega ya registra consecutivo.",
                solution="Edite el consecutivo existente para esta bodega.",
                field="bodega",
            ) from exc
        return {
            "message": "Consecutivo creado exitosamente",
            "data": ConsecutivoNotaCreditoCxpSerializer(obj).data,
        }

    @classmethod
    def update(cls, user, serializer) -> Dict:
        cls._validate_permissions(user, "change")
        if "bodega" in serializer.initial_data:
            cls._validar_bodega(serializer.initial_data.get("bodega"))
        cls._validar_consecutivo(serializer.initial_data.get("consecutivo"))
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as exc:
            raise CxpError(
                code="CXPCONNC_006",
                message="Los datos del consecutivo no son válidos.",
                solution="Revise los campos enviados e intente nuevamente.",
                field="consecutivo_nota_credito",
            ) from exc
        obj = serializer.save()
        return {
            "message": "Consecutivo modificado exitosamente",
            "data": ConsecutivoNotaCreditoCxpSerializer(obj).data,
        }

    @classmethod
    def delete(cls, user, obj_id: int) -> Dict:
        cls._validate_permissions(user, "delete")
        obj = ConsecutivoNotaCreditoCxp.objects.filter(id=obj_id).first()
        if not obj:
            raise CxpError(
                code="CXPCONNC_003",
                message="Consecutivo no existe.",
                solution="Verifique el consecutivo solicitado.",
                field="consecutivo_nota_credito",
                status_code=404,
            )
        data = ConsecutivoNotaCreditoCxpSerializer(obj).data
        obj.delete()
        return {"message": "Consecutivo eliminado exitosamente", "data": data}

    @classmethod
    def get_by_id(cls, user, obj_id: int) -> Dict:
        cls._validate_permissions(user, "view")
        obj = (
            ConsecutivoNotaCreditoCxp.objects.select_related("bodega")
            .filter(id=obj_id)
            .first()
        )
        if not obj:
            raise CxpError(
                code="CXPCONNC_003",
                message="Consecutivo no existe.",
                solution="Verifique el consecutivo solicitado.",
                field="consecutivo_nota_credito",
                status_code=404,
            )
        return {
            "message": "Información Consecutivo Notas Crédito CxP",
            "data": ConsecutivoNotaCreditoCxpSerializer(obj).data,
        }

    @classmethod
    def list_all(cls, user) -> Dict:
        cls._validate_permissions(user, "view")
        qs = ConsecutivoNotaCreditoCxp.objects.select_related("bodega").order_by("id")
        return {
            "message": "Consecutivos Nota Crédito CxP",
            "data": ConsecutivoNotaCreditoCxpSerializer(qs, many=True).data,
        }

    @classmethod
    def delete_all(cls, request) -> Dict:
        cls._validate_permissions(request.user, "delete")
        eliminados, _ = ConsecutivoNotaCreditoCxp.objects.all().delete()
        return {
            "message": "Consecutivos eliminados exitosamente",
            "data": {
                "eliminados": int(eliminados),
                "no_eliminados": 0,
            },
        }
