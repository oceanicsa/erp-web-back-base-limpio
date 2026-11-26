"""
Servicio para la lógica de negocio de Secciones POS (Bodega).
"""

from django.core.paginator import EmptyPage, Paginator
from django.db import transaction
from django.db.models import Q

from ewoa.core.utils.validators import normalizar_descripcion
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.models.bodega import Bodega
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaBodegaInactivaError,
    PosSeccionBodegaDatoInvalidoError,
    PosSeccionBodegaDescripcionDuplicadaError,
    PosSeccionBodegaEnUsoError,
    PosSeccionBodegaNotFoundError,
    PosSeccionBodegaPermissionError,
    PosSeccionBodegaRequiredFieldError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionBodega, PosSeccionMesa
from ewoa.pos.serializers.seccion_bodega import PosSeccionBodegaReadSerializer
from ewoa.pos.services.seccion_mesa_services import PosSeccionMesaService
from ewoa.pos.utils.coercion import is_blank

PERMISSION_ADD = "pos.add_posseccionbodega"
PERMISSION_CHANGE = "pos.change_posseccionbodega"
PERMISSION_DELETE = "pos.delete_posseccionbodega"
PERMISSION_VIEW = "pos.view_posseccionbodega"


class PosSeccionBodegaService:
    """Servicio para manejar la lógica de negocio de Sección Bodega POS."""

    @staticmethod
    def validate_permissions(user, action: str) -> None:
        if not user.is_authenticated:
            raise PosSeccionBodegaPermissionError()

        permission_map = {
            "create": PERMISSION_ADD,
            "read": PERMISSION_VIEW,
            "update": PERMISSION_CHANGE,
            "delete": PERMISSION_DELETE,
        }

        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise PosSeccionBodegaPermissionError()

    @staticmethod
    def _is_blank(value) -> bool:
        return is_blank(value)

    @staticmethod
    def validate_required_fields(data: dict) -> None:
        if PosSeccionBodegaService._is_blank(data.get("bodega")):
            raise PosSeccionBodegaRequiredFieldError(campo="bodega")
        if PosSeccionBodegaService._is_blank(data.get("descripcion")):
            raise PosSeccionBodegaRequiredFieldError(campo="descripcion")
        if data.get("capacidad_mesas") is None or (
            isinstance(data.get("capacidad_mesas"), str)
            and not data["capacidad_mesas"].strip()
        ):
            raise PosSeccionBodegaRequiredFieldError(campo="capacidad_mesas")

    @staticmethod
    def _parse_int(value, campo: str) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            raise PosSeccionBodegaDatoInvalidoError(campo=campo)
        if parsed < 0:
            raise PosSeccionBodegaDatoInvalidoError(campo=campo)
        return parsed

    @staticmethod
    def _get_bodega_activa(bodega_id: int) -> Bodega:
        bodega = Bodega.objects.filter(id=bodega_id).first()
        if not bodega:
            raise PosSeccionBodegaDatoInvalidoError(campo="bodega")
        if not bodega.activo:
            raise PosSeccionBodegaBodegaInactivaError()
        return bodega

    @staticmethod
    def _normalize_descripcion(descripcion: str) -> str:
        # normalizar_descripcion aplica la configuración global "case_descripcion"
        normalized = (normalizar_descripcion(descripcion) or "").strip()
        if not normalized:
            raise PosSeccionBodegaRequiredFieldError(campo="descripcion")
        return normalized

    @staticmethod
    def validate_descripcion_duplicada(
        *, bodega: Bodega, descripcion: str, exclude_seccion_id: int | None = None
    ) -> None:
        qs = PosSeccionBodega.objects.filter(
            bodega=bodega, descripcion__iexact=descripcion
        )
        if exclude_seccion_id is not None:
            qs = qs.exclude(id=exclude_seccion_id)
        if qs.exists():
            raise PosSeccionBodegaDescripcionDuplicadaError()

    @staticmethod
    def _build_response_data(seccion: PosSeccionBodega) -> dict:
        serializer = PosSeccionBodegaReadSerializer(seccion)
        return serializer.data

    @staticmethod
    @transaction.atomic
    def create_seccion(user, data: dict) -> dict:
        PosSeccionBodegaService.validate_permissions(user, "create")
        PosSeccionBodegaService.validate_required_fields(data)

        descripcion = PosSeccionBodegaService._normalize_descripcion(
            data["descripcion"]
        )
        bodega_id = PosSeccionBodegaService._parse_int(data["bodega"], "bodega")
        capacidad_mesas = PosSeccionBodegaService._parse_int(
            data["capacidad_mesas"], "capacidad_mesas"
        )
        # prefijo es opcional; si viene vacío lo guardamos como None
        prefijo_raw = data.get("prefijo")
        prefijo = prefijo_raw.strip() if isinstance(prefijo_raw, str) else None
        if prefijo == "":
            prefijo = None
        bodega = PosSeccionBodegaService._get_bodega_activa(bodega_id)

        PosSeccionBodegaService.validate_descripcion_duplicada(
            bodega=bodega, descripcion=descripcion
        )

        ubicacion_raw = data.get("ubicacion")
        ubicacion = ubicacion_raw.strip() if isinstance(ubicacion_raw, str) else None
        if ubicacion == "":
            ubicacion = None

        seccion = PosSeccionBodega.objects.create(
            bodega=bodega,
            descripcion=descripcion,
            ubicacion=ubicacion,
            capacidad_mesas=capacidad_mesas,
            prefijo=prefijo,
            activo=True,  # Siempre activa al adicionar
        )

        mesas_info = None
        if data.get("crear_mesas") is True:
            PosSeccionMesaService.validate_permissions(user, "create")
            raw_capacidad = data.get("capacidad_mesa")
            capacidad_por_defecto = (
                0
                if PosSeccionBodegaService._is_blank(raw_capacidad)
                else PosSeccionBodegaService._parse_int(raw_capacidad, "capacidad_mesa")
            )
            mesas_result = PosSeccionMesaService._crear_mesas_para_seccion(
                seccion, capacidad_por_defecto=capacidad_por_defecto
            )
            mesas_info = mesas_result.get("data")

        response_data = PosSeccionBodegaService._build_response_data(seccion)
        if mesas_info is not None:
            response_data["mesas_creadas"] = mesas_info

        return {
            "message": "Sección creada exitosamente",
            "data": response_data,
        }

    @staticmethod
    @transaction.atomic
    def update_seccion(user, seccion_id: int, data: dict) -> dict:
        PosSeccionBodegaService.validate_permissions(user, "update")
        PosSeccionBodegaService.validate_required_fields(data)

        try:
            seccion = PosSeccionBodega.objects.get(id=seccion_id)
        except PosSeccionBodega.DoesNotExist:
            raise PosSeccionBodegaNotFoundError()

        descripcion = PosSeccionBodegaService._normalize_descripcion(
            data["descripcion"]
        )
        bodega_id = PosSeccionBodegaService._parse_int(data["bodega"], "bodega")
        capacidad_mesas = PosSeccionBodegaService._parse_int(
            data["capacidad_mesas"], "capacidad_mesas"
        )
        bodega = PosSeccionBodegaService._get_bodega_activa(bodega_id)

        PosSeccionBodegaService.validate_descripcion_duplicada(
            bodega=bodega, descripcion=descripcion, exclude_seccion_id=seccion_id
        )

        ubicacion_raw = data.get("ubicacion")
        ubicacion = ubicacion_raw.strip() if isinstance(ubicacion_raw, str) else None
        if ubicacion == "":
            ubicacion = None

        prefijo_raw = data.get("prefijo", None)
        prefijo = prefijo_raw.strip() if isinstance(prefijo_raw, str) else None
        if prefijo == "":
            prefijo = None

        seccion.bodega = bodega
        seccion.descripcion = descripcion
        seccion.ubicacion = ubicacion
        seccion.capacidad_mesas = capacidad_mesas
        seccion.prefijo = prefijo

        if "activo" in data:
            from ewoa.pos.utils.coercion import coerce_bool_param

            seccion.activo = coerce_bool_param(data.get("activo"))

        seccion.save()
        seccion.refresh_from_db()

        return {
            "message": "Sección modificada exitosamente",
            "data": PosSeccionBodegaService._build_response_data(seccion),
        }

    @staticmethod
    @transaction.atomic
    def delete_seccion(user, seccion_id: int) -> dict:
        PosSeccionBodegaService.validate_permissions(user, "delete")

        try:
            seccion = PosSeccionBodega.objects.get(id=seccion_id)
        except PosSeccionBodega.DoesNotExist:
            raise PosSeccionBodegaNotFoundError()

        en_uso = PosSeccionMesa.objects.filter(seccion_bodega=seccion).exists()
        if en_uso:
            raise PosSeccionBodegaEnUsoError()

        data = PosSeccionBodegaService._build_response_data(seccion)
        seccion.delete()

        return {
            "message": "Sección eliminada exitosamente",
            "data": data,
        }

    @staticmethod
    @transaction.atomic
    def delete_all_secciones(user, request=None) -> dict:
        PosSeccionBodegaService.validate_permissions(user, "delete")

        total = PosSeccionBodega.objects.count()
        if total == 0:
            return {
                "message": "Secciones eliminadas exitosamente",
                "data": {"eliminados": 0, "no_eliminados": 0},
            }

        used_ids = list(
            PosSeccionMesa.objects.values_list(
                "seccion_bodega_id", flat=True
            ).distinct()
        )

        qs_a_eliminar = PosSeccionBodega.objects.exclude(id__in=used_ids)
        eliminados = qs_a_eliminar.count()
        no_eliminados = PosSeccionBodega.objects.filter(id__in=used_ids).count()

        qs_a_eliminar.delete()

        return {
            "message": "Secciones eliminadas exitosamente",
            "data": {"eliminados": eliminados, "no_eliminados": no_eliminados},
        }

    @staticmethod
    def _apply_search_filter(qs, search: str | None):
        if PosSeccionBodegaService._is_blank(search):
            return qs
        search_norm = str(search).strip()
        if not search_norm:
            return qs
        # Coincide con campos descriptivos y ubicación/prefijo (si aplica).
        return qs.filter(
            Q(descripcion__icontains=search_norm)
            | Q(ubicacion__icontains=search_norm)
            | Q(prefijo__icontains=search_norm)
        )

    @staticmethod
    def list_page_from_queryset(qs, *, page: int, page_size: int) -> dict:
        """
        Paginación consistente con otros endpoints del POS.
        Retorna estructura: { data, pagination }.
        """
        page = max(1, int(page))
        page_size = max(1, int(page_size))
        paginator = Paginator(qs, page_size)
        try:
            page_obj = paginator.page(page)
        except EmptyPage:
            if paginator.num_pages >= 1:
                page_obj = paginator.page(paginator.num_pages)
            else:
                return {
                    "data": [],
                    "pagination": {
                        "count": 0,
                        "page": 1,
                        "page_size": page_size,
                        "num_pages": 0,
                        "next": False,
                        "previous": False,
                    },
                }

        items = list(page_obj.object_list)
        data = [PosSeccionBodegaService._build_response_data(s) for s in items]

        return {
            "data": data,
            "pagination": {
                "count": paginator.count,
                "page": page_obj.number,
                "page_size": page_size,
                "num_pages": paginator.num_pages,
                "next": page_obj.has_next(),
                "previous": page_obj.has_previous(),
            },
        }

    @staticmethod
    def list_secciones(
        user,
        bodega_id: int | str | None,
        *,
        search: str | None = None,
        page: int | None = None,
        page_size: int | None = None,
    ) -> dict:
        PosSeccionBodegaService.validate_permissions(user, "read")

        if PosSeccionBodegaService._is_blank(bodega_id):
            raise PosSeccionBodegaRequiredFieldError(campo="bodega")

        try:
            bodega_id_int = int(bodega_id)
        except (TypeError, ValueError):
            raise PosSeccionBodegaDatoInvalidoError(campo="bodega")

        # BOD_003 si bodega no existe
        bodega = Bodega.objects.filter(id=bodega_id_int).first()
        if not bodega:
            raise BodegaNotFoundError()

        qs = PosSeccionBodega.objects.filter(bodega=bodega).all()
        qs = PosSeccionBodegaService._apply_search_filter(qs, search)
        qs = qs.order_by("descripcion")

        if page is not None and page_size is not None:
            page_chunk = PosSeccionBodegaService.list_page_from_queryset(
                qs, page=page, page_size=page_size
            )
            return {
                "message": "Secciones de mesas",
                "data": page_chunk["data"],
                "pagination": page_chunk["pagination"],
            }

        data = [PosSeccionBodegaService._build_response_data(s) for s in qs]
        return {"message": "Secciones de mesas", "data": data}

    @staticmethod
    def list_secciones_general(
        user,
        *,
        search: str | None = None,
        page: int | None = None,
        page_size: int | None = None,
    ) -> dict:
        """
        Listado de secciones POS sin filtro por bodega.
        """
        PosSeccionBodegaService.validate_permissions(user, "read")

        qs = PosSeccionBodega.objects.all()
        qs = PosSeccionBodegaService._apply_search_filter(qs, search)
        qs = qs.order_by("descripcion")

        if page is not None and page_size is not None:
            page_chunk = PosSeccionBodegaService.list_page_from_queryset(
                qs, page=page, page_size=page_size
            )
            return {
                "message": "Secciones de mesas",
                "data": page_chunk["data"],
                "pagination": page_chunk["pagination"],
            }

        data = [PosSeccionBodegaService._build_response_data(s) for s in qs]
        return {"message": "Secciones de mesas", "data": data}

    @staticmethod
    def get_seccion_by_id(user, seccion_id: int) -> dict:
        PosSeccionBodegaService.validate_permissions(user, "read")

        try:
            seccion = PosSeccionBodega.objects.get(id=seccion_id)
        except PosSeccionBodega.DoesNotExist:
            raise PosSeccionBodegaNotFoundError()

        return {
            "message": "Información Sección mesa",
            "data": PosSeccionBodegaService._build_response_data(seccion),
        }
