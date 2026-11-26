"""
Servicio para la lógica de negocio de Mesas POS.
"""

from typing import Any, Dict, Set

from django.contrib.auth.models import AbstractUser
from django.core.paginator import EmptyPage, Paginator
from django.db import transaction
from django.db.models import Q

from ewoa.core.utils.validators import normalizar_descripcion
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.models.bodega import Bodega
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaBodegaInactivaError,
    PosSeccionBodegaNotFoundError,
)
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaCapacidadExcedidaError,
    PosSeccionMesaDatoInvalidoError,
    PosSeccionMesaDescripcionDuplicadaError,
    PosSeccionMesaEnUsoError,
    PosSeccionMesaNotFoundError,
    PosSeccionMesaPermissionError,
    PosSeccionMesaRequiredFieldError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionBodega, PosSeccionMesa
from ewoa.pos.serializers.seccion_mesa import PosSeccionMesaReadSerializer
from ewoa.pos.utils.coercion import is_blank

PERMISSION_ADD = "pos.add_posseccionmesa"
PERMISSION_CHANGE = "pos.change_posseccionmesa"
PERMISSION_DELETE = "pos.delete_posseccionmesa"
PERMISSION_VIEW = "pos.view_posseccionmesa"


class PosSeccionMesaService:
    """Servicio para manejar CRUD de Mesas POS."""

    _RELACIONES_MESA_CACHE: list[tuple[Any, str]] | None = None

    @staticmethod
    def validate_permissions(user: AbstractUser, action: str) -> None:
        if not user.is_authenticated:
            raise PosSeccionMesaPermissionError()

        permission_map = {
            "create": PERMISSION_ADD,
            "read": PERMISSION_VIEW,
            "update": PERMISSION_CHANGE,
            "delete": PERMISSION_DELETE,
        }
        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise PosSeccionMesaPermissionError()

    @staticmethod
    def _is_blank(value: Any) -> bool:
        return is_blank(value)

    @staticmethod
    def _parse_int(value: Any, campo: str) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            raise PosSeccionMesaDatoInvalidoError(campo=campo)
        if parsed < 0:
            raise PosSeccionMesaDatoInvalidoError(campo=campo)
        return parsed

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        if PosSeccionMesaService._is_blank(data.get("seccion")):
            raise PosSeccionMesaRequiredFieldError(campo="seccion")
        if PosSeccionMesaService._is_blank(data.get("descripcion")):
            raise PosSeccionMesaRequiredFieldError(campo="descripcion")

    @staticmethod
    def _normalize_descripcion(descripcion: str) -> str:
        normalized = (normalizar_descripcion(descripcion) or "").strip()
        if not normalized:
            raise PosSeccionMesaRequiredFieldError(campo="descripcion")
        return normalized

    @staticmethod
    def _get_seccion_activa(seccion_id: int) -> PosSeccionBodega:
        seccion = PosSeccionBodega.objects.filter(id=seccion_id).first()
        if not seccion:
            # Spec: para crear una mesa en sección no existente -> MESSEC_006
            raise PosSeccionMesaDatoInvalidoError(campo="seccion")
        if not seccion.activo:
            raise PosSeccionBodegaBodegaInactivaError()
        return seccion

    @staticmethod
    def _validate_descripcion_duplicada(
        seccion: PosSeccionBodega, descripcion: str, exclude_id: int | None = None
    ) -> None:
        qs = PosSeccionMesa.objects.filter(
            seccion_bodega=seccion, descripcion__iexact=descripcion
        )
        if exclude_id is not None:
            qs = qs.exclude(id=exclude_id)
        if qs.exists():
            raise PosSeccionMesaDescripcionDuplicadaError()

    @staticmethod
    def _validate_capacidad_seccion(seccion: PosSeccionBodega) -> None:
        """
        Valida que la sección tenga cupo disponible para crear una mesa.
        Usa seccion_bodega.capacidad_mesas y cuenta las mesas ya creadas.
        Si capacidad_mesas es 0, se considera sin límite.
        """
        capacidad_max = seccion.capacidad_mesas or 0
        if capacidad_max <= 0:
            return
        mesas_actuales = PosSeccionMesa.objects.filter(seccion_bodega=seccion).count()
        if mesas_actuales >= capacidad_max:
            raise PosSeccionMesaCapacidadExcedidaError(
                capacidad=capacidad_max,
                actual=mesas_actuales,
            )

    @staticmethod
    def _build_response_data(mesa: PosSeccionMesa) -> dict:
        return PosSeccionMesaReadSerializer(mesa).data

    @staticmethod
    @transaction.atomic
    def create_mesa(user, data: dict) -> dict:
        PosSeccionMesaService.validate_permissions(user, "create")
        PosSeccionMesaService.validate_required_fields(data)

        seccion_id = PosSeccionMesaService._parse_int(data["seccion"], "seccion")
        seccion = PosSeccionMesaService._get_seccion_activa(seccion_id)

        descripcion = PosSeccionMesaService._normalize_descripcion(data["descripcion"])

        capacidad_raw = data.get("capacidad", 0)
        capacidad = PosSeccionMesaService._parse_int(capacidad_raw, "capacidad")

        PosSeccionMesaService._validate_descripcion_duplicada(
            seccion=seccion, descripcion=descripcion
        )
        PosSeccionMesaService._validate_capacidad_seccion(seccion)

        mesa = PosSeccionMesa.objects.create(
            seccion_bodega=seccion,
            descripcion=descripcion,
            capacidad=capacidad,
            activo=True,  # Siempre activa al adicionar
        )

        return {
            "message": "Mesa creada exitosamente",
            "data": PosSeccionMesaService._build_response_data(mesa),
        }

    @staticmethod
    @transaction.atomic
    def update_mesa(user, mesa_id: int, data: dict) -> dict:
        PosSeccionMesaService.validate_permissions(user, "update")
        PosSeccionMesaService.validate_required_fields(data)

        try:
            mesa = PosSeccionMesa.objects.get(id=mesa_id)
        except PosSeccionMesa.DoesNotExist:
            raise PosSeccionMesaNotFoundError()

        seccion_id = PosSeccionMesaService._parse_int(data["seccion"], "seccion")
        seccion = PosSeccionMesaService._get_seccion_activa(seccion_id)

        descripcion = PosSeccionMesaService._normalize_descripcion(data["descripcion"])
        capacidad_raw = data.get("capacidad", mesa.capacidad)
        capacidad = PosSeccionMesaService._parse_int(capacidad_raw, "capacidad")

        PosSeccionMesaService._validate_descripcion_duplicada(
            seccion=seccion, descripcion=descripcion, exclude_id=mesa_id
        )
        if mesa.seccion_bodega_id != seccion.id:
            PosSeccionMesaService._validate_capacidad_seccion(seccion)

        mesa.seccion_bodega = seccion
        mesa.descripcion = descripcion
        mesa.capacidad = capacidad

        if "activo" in data:
            from ewoa.pos.utils.coercion import coerce_bool_param

            mesa.activo = coerce_bool_param(data.get("activo"))
        mesa.save()
        mesa.refresh_from_db()

        return {
            "message": "Mesa modificada exitosamente",
            "data": PosSeccionMesaService._build_response_data(mesa),
        }

    @staticmethod
    def _get_relaciones_referencian_pos_seccion_mesa() -> list[tuple[Any, str]]:
        """
        Introspección: encontrar campos relación que apunten a PosSeccionMesa.
        """
        if PosSeccionMesaService._RELACIONES_MESA_CACHE is not None:
            return PosSeccionMesaService._RELACIONES_MESA_CACHE

        from django.apps import apps

        refs: list[tuple[Any, str]] = []
        target_model = PosSeccionMesa
        for model in apps.get_models():
            for field in model._meta.get_fields():
                if (
                    getattr(field, "is_relation", False)
                    and hasattr(field, "remote_field")
                    and field.remote_field
                ):
                    if field.remote_field.model == target_model:
                        # Guardamos (model, nombre_campo_en_model)
                        refs.append((model, field.name))
        PosSeccionMesaService._RELACIONES_MESA_CACHE = refs
        return refs

    @staticmethod
    def _validate_mesa_not_in_use(mesa: PosSeccionMesa) -> None:
        """
        Si existe cualquier relación FK/OneToOne/M2M a PosSeccionMesa, bloquea delete.
        """
        # Solo FK y OneToOne (relaciones inversas directas)
        refs = PosSeccionMesaService._get_relaciones_referencian_pos_seccion_mesa()
        for model_cls, campo in refs:
            try:
                if model_cls.objects.filter(**{campo: mesa}).exists():
                    raise PosSeccionMesaEnUsoError()
            except PosSeccionMesaEnUsoError:
                raise
            except Exception:
                # Si una relación no es consultable (ej. M2M sin campo name esperado), ignorar.
                continue

    @staticmethod
    def _get_ids_mesas_en_uso() -> Set[int]:
        refs = PosSeccionMesaService._get_relaciones_referencian_pos_seccion_mesa()
        ids: Set[int] = set()
        for model_cls, campo in refs:
            try:
                # Para FK: campo suele ser FK_id; si no, cae en el valor del modelo
                for obj in (
                    model_cls.objects.all()
                    .values_list(f"{campo}_id", flat=True)
                    .distinct()
                ):
                    if obj is not None:
                        ids.add(int(obj))
            except Exception:
                continue
        return ids

    @staticmethod
    @transaction.atomic
    def delete_mesa(user, mesa_id: int) -> dict:
        PosSeccionMesaService.validate_permissions(user, "delete")

        try:
            mesa = PosSeccionMesa.objects.get(id=mesa_id)
        except PosSeccionMesa.DoesNotExist:
            raise PosSeccionMesaNotFoundError()

        PosSeccionMesaService._validate_mesa_not_in_use(mesa)

        data = PosSeccionMesaService._build_response_data(mesa)
        mesa.delete()

        return {
            "message": "Mesa eliminada exitosamente",
            "data": data,
        }

    @staticmethod
    @transaction.atomic
    def delete_all_mesas(user, request=None) -> dict:
        PosSeccionMesaService.validate_permissions(user, "delete")

        total = PosSeccionMesa.objects.count()
        if total == 0:
            return {
                "message": "Mesas eliminadas exitosamente",
                "data": {"eliminados": 0, "no_eliminados": 0},
            }

        used_ids = PosSeccionMesaService._get_ids_mesas_en_uso()

        qs_a_eliminar = PosSeccionMesa.objects.all()
        if used_ids:
            qs_a_eliminar = qs_a_eliminar.exclude(id__in=used_ids)

        eliminados = qs_a_eliminar.count()
        no_eliminados = (
            PosSeccionMesa.objects.filter(id__in=used_ids).count() if used_ids else 0
        )

        qs_a_eliminar.delete()

        return {
            "message": "Mesas eliminadas exitosamente",
            "data": {"eliminados": eliminados, "no_eliminados": no_eliminados},
        }

    @staticmethod
    def list_page_from_queryset(
        qs,
        *,
        page: int,
        page_size: int,
    ) -> dict:
        """
        Pagina un queryset de PosSeccionMesa ya filtrado y ordenado; serializa solo el slice.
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
        data = [PosSeccionMesaService._build_response_data(m) for m in items]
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
    def list_mesas(
        user,
        seccion_id: int | str | None = None,
        bodega_id: int | str | None = None,
        search: str | None = None,
        page: int | None = None,
        page_size: int | None = None,
    ) -> dict:
        PosSeccionMesaService.validate_permissions(user, "read")

        qs = PosSeccionMesa.objects.select_related("seccion_bodega__bodega").all()
        message = "Mesas"

        if not PosSeccionMesaService._is_blank(seccion_id):
            try:
                seccion_id_int = int(seccion_id)
            except (TypeError, ValueError):
                raise PosSeccionMesaDatoInvalidoError(campo="seccion")

            seccion = PosSeccionBodega.objects.filter(id=seccion_id_int).first()
            if not seccion:
                raise PosSeccionBodegaNotFoundError()
            qs = qs.filter(seccion_bodega=seccion)
            message = "Mesas de sección"
        elif not PosSeccionMesaService._is_blank(bodega_id):
            try:
                bodega_id_int = int(bodega_id)
            except (TypeError, ValueError):
                raise PosSeccionMesaDatoInvalidoError(campo="bodega")

            if not Bodega.objects.filter(id=bodega_id_int).exists():
                raise BodegaNotFoundError()
            qs = qs.filter(seccion_bodega__bodega_id=bodega_id_int)
            message = "Mesas de bodega"

        qs = qs.order_by("seccion_bodega__descripcion", "descripcion")

        if not PosSeccionMesaService._is_blank(search):
            search_norm = str(search).strip()
            if search_norm:
                qs = qs.filter(
                    Q(descripcion__icontains=search_norm)
                    | Q(seccion_bodega__descripcion__icontains=search_norm)
                )

        if page is not None and page_size is not None:
            page_chunk = PosSeccionMesaService.list_page_from_queryset(
                qs, page=page, page_size=page_size
            )
            return {
                "message": message,
                "data": page_chunk["data"],
                "pagination": page_chunk["pagination"],
            }

        data = [PosSeccionMesaService._build_response_data(m) for m in qs]
        return {"message": message, "data": data}

    @staticmethod
    def get_mesa_by_id(user, mesa_id: int) -> dict:
        PosSeccionMesaService.validate_permissions(user, "read")

        try:
            mesa = PosSeccionMesa.objects.select_related("seccion_bodega").get(
                id=mesa_id
            )
        except PosSeccionMesa.DoesNotExist:
            raise PosSeccionMesaNotFoundError()

        return {
            "message": "Información Sección mesa",
            "data": PosSeccionMesaService._build_response_data(mesa),
        }

    @staticmethod
    def _crear_mesas_para_seccion(
        seccion: PosSeccionBodega, capacidad_por_defecto: int = 0
    ) -> dict:
        """
        Crea mesas faltantes para una sección de bodega POS hasta completar
        `capacidad_mesas`. Lógica reutilizable sin validación de permisos.

        - Si ya existe una mesa con la descripción que le corresponde, se omite.
        - Si no existe, se crea una mesa activa con capacidad por defecto.
        - La descripción se construye como: f"{prefijo}{n}" (si prefijo existe),
          o como str(n) si prefijo es None/blank.
        """
        cantidad_mesas = int(seccion.capacidad_mesas or 0)
        if cantidad_mesas <= 0:
            return {
                "message": "Creación automática de mesas no realizada",
                "data": {
                    "seccion_bodega_id": seccion.id,
                    "capacidad_mesas": 0,
                    "creadas": 0,
                    "omitidas": 0,
                    "razon": (
                        "La sección no tiene capacidad configurada para crear mesas "
                    ),
                },
            }

        prefijo_base = (seccion.prefijo or "").strip()

        existentes: Set[str] = set(
            m.descripcion.strip().lower()
            for m in PosSeccionMesa.objects.filter(seccion_bodega=seccion).all()
            if m.descripcion
        )

        created = 0
        omitted = 0

        for n in range(1, cantidad_mesas + 1):
            descripcion = f"{prefijo_base}{n}" if prefijo_base else str(n)
            descripcion_norm = PosSeccionMesaService._normalize_descripcion(descripcion)
            if descripcion_norm.lower() in existentes:
                omitted += 1
                continue

            PosSeccionMesa.objects.create(
                seccion_bodega=seccion,
                descripcion=descripcion_norm,
                capacidad=capacidad_por_defecto,
                activo=True,
            )
            created += 1

        return {
            "message": "Creación automática de mesas completada",
            "data": {
                "seccion_bodega_id": seccion.id,
                "capacidad_mesas": cantidad_mesas,
                "creadas": created,
                "omitidas": omitted,
            },
        }

    @staticmethod
    @transaction.atomic
    def crear_mesas_automaticas(user, data: dict) -> dict:
        """
        Crea mesas faltantes para una sección de bodega POS hasta completar
        `capacidad_mesas`. Valida permisos y obtiene sección desde data.
        """
        PosSeccionMesaService.validate_permissions(user, "create")

        seccion_bodega_id_raw = data.get("seccion") or data.get("seccion_bodega")
        if PosSeccionMesaService._is_blank(seccion_bodega_id_raw):
            raise PosSeccionMesaRequiredFieldError(campo="seccion")

        seccion_bodega_id = PosSeccionMesaService._parse_int(
            seccion_bodega_id_raw, "seccion"
        )
        seccion = PosSeccionMesaService._get_seccion_activa(seccion_bodega_id)

        capacidad_por_defecto_raw = data.get("capacidad_mesa", 0)
        capacidad_por_defecto = PosSeccionMesaService._parse_int(
            capacidad_por_defecto_raw, "capacidad"
        )

        return PosSeccionMesaService._crear_mesas_para_seccion(
            seccion, capacidad_por_defecto
        )
