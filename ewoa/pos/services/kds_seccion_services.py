"""
Servicio para la lógica de negocio de Secciones KDS.
"""

from django.db import transaction

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.errors.errores_grupo import GrupoInactivoError, GrupoNotFoundError
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.grupo import Grupo
from ewoa.pos.errors.errores_kds_seccion import (
    GrupoSeccionAsociadoError,
    KdsSeccionGruposRemovidosError,
    KdsSeccionNotFoundError,
    KdsSeccionPermissionError,
    KdsSeccionRequiredFieldError,
)
from ewoa.pos.models.kds import PosKdsGrupoSeccion, PosKdsSeccion
from ewoa.pos.serializers.kds_seccion import KdsSeccionReadSerializer
from ewoa.users.utils import resolve_tenant_bodega_id_for_user

PERMISSION_ADD = "pos.add_poskdsseccion"
PERMISSION_CHANGE = "pos.change_poskdsseccion"
PERMISSION_DELETE = "pos.delete_poskdsseccion"
PERMISSION_VIEW = "pos.view_poskdsseccion"


class KdsSeccionService:
    """Servicio para manejar la lógica de negocio de Secciones KDS."""

    @staticmethod
    def validate_permissions(user, action: str) -> None:
        """Validar permisos del usuario para la acción especificada."""
        if not user.is_authenticated:
            raise KdsSeccionPermissionError()

        permission_map = {
            "create": PERMISSION_ADD,
            "read": PERMISSION_VIEW,
            "update": PERMISSION_CHANGE,
            "delete": PERMISSION_DELETE,
        }
        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise KdsSeccionPermissionError()

    @staticmethod
    def validate_required_fields(data: dict) -> None:
        """Validar campos requeridos."""
        descripcion = data.get("descripcion")
        if descripcion is None or (
            isinstance(descripcion, str) and not descripcion.strip()
        ):
            raise KdsSeccionRequiredFieldError(campo="descripcion")

        raw_bodega = data.get("bodega")
        if raw_bodega is None or raw_bodega == "":
            raise KdsSeccionRequiredFieldError(campo="bodega")

    @staticmethod
    def _normalizar_bodega_id(raw) -> int:
        if raw is None or raw == "":
            raise KdsSeccionRequiredFieldError(campo="bodega")
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise KdsSeccionRequiredFieldError(
                detail={
                    "message": "Bodega inválida",
                    "errors": [
                        {
                            "code": "KDSSEC_003",
                            "message": "El identificador de bodega no es válido",
                            "solution": "Seleccione una bodega válida",
                            "field": "bodega",
                        }
                    ],
                }
            ) from exc

    @staticmethod
    def validate_bodega_existe(bodega_id: int) -> None:
        if not Bodega.objects.filter(pk=bodega_id).exists():
            raise BodegaNotFoundError()

    @staticmethod
    def validate_no_grupos_removidos_on_create(data: dict) -> None:
        """Al adicionar no se permite grupos_removidos."""
        grupos_removidos = data.get("grupos_removidos") or []
        if grupos_removidos:
            raise KdsSeccionGruposRemovidosError()

    @staticmethod
    def validate_grupos_activos(grupo_ids: list[int]) -> None:
        """Validar que todos los grupos estén activos."""
        if not grupo_ids:
            return
        if Grupo.objects.filter(id__in=grupo_ids, activo=False).exists():
            raise GrupoInactivoError()

    @staticmethod
    def validate_grupos_existen(grupo_ids: list[int]) -> None:
        """Validar que todos los grupos existan."""
        if not grupo_ids:
            return
        existentes = set(
            Grupo.objects.filter(id__in=grupo_ids).values_list("id", flat=True)
        )
        faltantes = set(grupo_ids) - existentes
        if faltantes:
            raise GrupoNotFoundError(
                detail={
                    "message": "No se halló grupo",
                    "errors": [
                        {
                            "code": "GRUPO_003",
                            "message": f"No existen los grupos: {list(faltantes)}",
                            "solution": "Verificar que los grupos existan",
                            "field": "grupos_adicionados",
                        }
                    ],
                }
            )

    @staticmethod
    def _etiquetas_grupos_para_error(grupo_ids: list[int]) -> str:
        """Lista de descripciones de grupo para mensajes de error (sin ids)."""
        if not grupo_ids:
            return ""
        ids_unicos = list(dict.fromkeys(grupo_ids))
        filas = (
            Grupo.objects.filter(id__in=ids_unicos)
            .order_by("descripcion")
            .values_list("id", "descripcion")
        )
        por_id = {pk: (desc or "").strip() for pk, desc in filas}
        partes = []
        for gid in ids_unicos:
            desc = por_id.get(gid, "").strip()
            partes.append(desc if desc else "—")
        return ", ".join(partes)

    @staticmethod
    def validate_grupos_no_asociados_a_otra_seccion(
        grupo_ids: list[int],
        *,
        bodega_id: int,
        exclude_seccion_id: int | None = None,
    ) -> None:
        """
        Validar que los grupos no estén ya en otra sección KDS de la **misma** bodega.

        En otra bodega se permite reutilizar el mismo grupo (GRUSEC_002 solo aplica
        dentro de la bodega).
        """
        if not grupo_ids:
            return
        qs = PosKdsGrupoSeccion.objects.filter(
            grupo_id__in=grupo_ids,
            seccion__bodega_id=bodega_id,
        )
        if exclude_seccion_id:
            qs = qs.exclude(seccion_id=exclude_seccion_id)
        conflicts = list(qs)
        if not conflicts:
            return
        gids = list(dict.fromkeys(c.grupo_id for c in conflicts))
        etiquetas = KdsSeccionService._etiquetas_grupos_para_error(gids)
        raise GrupoSeccionAsociadoError(
            detail={
                "message": "Grupos ya asociados a otra sección KDS",
                "errors": [
                    {
                        "code": "GRUSEC_002",
                        "message": (
                            "No se pueden asociar los siguientes grupos porque ya "
                            f"pertenecen a otra estación de cocina de esta misma bodega: {etiquetas}."
                        ),
                        "solution": (
                            "Quite esos grupos de la otra estación de cocina de la bodega o "
                            "elija otros grupos."
                        ),
                        "field": "grupos_adicionados",
                    }
                ],
            }
        )

    @staticmethod
    def _build_response_data(seccion: PosKdsSeccion) -> dict:
        """Construir datos de respuesta en formato estándar."""
        serializer = KdsSeccionReadSerializer(seccion)
        return serializer.data

    @staticmethod
    @transaction.atomic
    def create_seccion(user, data: dict) -> dict:
        """Crear nueva sección KDS."""
        KdsSeccionService.validate_permissions(user, "create")
        KdsSeccionService.validate_required_fields(data)
        KdsSeccionService.validate_no_grupos_removidos_on_create(data)

        descripcion = (data.get("descripcion") or "").strip()
        grupos_adicionados = data.get("grupos_adicionados") or []
        bodega_id = KdsSeccionService._normalizar_bodega_id(data["bodega"])
        KdsSeccionService.validate_bodega_existe(bodega_id)

        # Validar unicidad
        if PosKdsSeccion.objects.filter(descripcion__iexact=descripcion).exists():
            raise KdsSeccionRequiredFieldError(
                detail={
                    "message": "Sección ya existente",
                    "errors": [
                        {
                            "code": "KDSSEC_002",
                            "message": f"Ya existe una sección con descripción '{descripcion}'",
                            "solution": "Usar una descripción única",
                            "field": "descripcion",
                        }
                    ],
                }
            )

        # Validar grupos
        KdsSeccionService.validate_grupos_existen(grupos_adicionados)
        KdsSeccionService.validate_grupos_activos(grupos_adicionados)
        KdsSeccionService.validate_grupos_no_asociados_a_otra_seccion(
            grupos_adicionados,
            bodega_id=bodega_id,
        )

        # Crear sección (siempre activa al adicionar)
        create_fields = {
            "descripcion": descripcion,
            "activo": True,
            "bodega_id": bodega_id,
        }
        if "impresora_id" in data:
            create_fields["impresora_id"] = data.get("impresora_id")
        if "nombre_impresora" in data:
            nombre_imp = data.get("nombre_impresora")
            if nombre_imp is None:
                create_fields["nombre_impresora"] = None
            else:
                create_fields["nombre_impresora"] = str(nombre_imp).strip() or None
        seccion = PosKdsSeccion.objects.create(**create_fields)

        # Asociaciones: alinear bodega denormalizada con la de la sección
        # (filas históricas pueden quedar desfasadas tras mover la sección).
        for asociacion in PosKdsGrupoSeccion.objects.filter(
            grupo_id__in=grupos_adicionados
        ).select_related("seccion"):
            bodega_real = asociacion.seccion.bodega_id
            if asociacion.bodega_id != bodega_real:
                PosKdsGrupoSeccion.objects.filter(pk=asociacion.pk).update(
                    bodega_id=bodega_real
                )

        # Asociar grupos
        for grupo_id in grupos_adicionados:
            PosKdsGrupoSeccion.objects.create(
                seccion=seccion,
                grupo_id=grupo_id,
                bodega_id=bodega_id,
            )

        # Precarga para evitar consultas extra al serializar.
        seccion = (
            PosKdsSeccion.objects.select_related("bodega")
            .prefetch_related("grupos_seccion__grupo")
            .get(id=seccion.id)
        )

        return {
            "message": "Sección creada exitosamente",
            "data": KdsSeccionService._build_response_data(seccion),
        }

    @staticmethod
    @transaction.atomic
    def update_seccion(user, seccion_id: int, data: dict) -> dict:
        """Actualizar sección KDS existente."""
        KdsSeccionService.validate_permissions(user, "update")
        KdsSeccionService.validate_required_fields(data)

        try:
            seccion = PosKdsSeccion.objects.get(id=seccion_id)
        except PosKdsSeccion.DoesNotExist:
            raise KdsSeccionNotFoundError()

        descripcion = (data.get("descripcion") or "").strip()
        grupos_adicionados = data.get("grupos_adicionados") or []
        grupos_removidos = data.get("grupos_removidos") or []
        activo = data.get("activo")
        if activo is not None:
            seccion.activo = activo

        bodega_id = KdsSeccionService._normalizar_bodega_id(data["bodega"])
        KdsSeccionService.validate_bodega_existe(bodega_id)
        bodega_anterior_id = seccion.bodega_id
        seccion.bodega_id = bodega_id

        if "impresora_id" in data:
            seccion.impresora_id = data.get("impresora_id")
        if "nombre_impresora" in data:
            nombre_imp = data.get("nombre_impresora")
            if nombre_imp is None:
                seccion.nombre_impresora = None
            else:
                seccion.nombre_impresora = str(nombre_imp).strip() or None

        # Validar unicidad (excluyendo la actual)
        if (
            PosKdsSeccion.objects.filter(descripcion__iexact=descripcion)
            .exclude(id=seccion_id)
            .exists()
        ):
            raise KdsSeccionRequiredFieldError(
                detail={
                    "message": "Sección ya existente",
                    "errors": [
                        {
                            "code": "KDSSEC_002",
                            "message": f"Ya existe una sección con descripción '{descripcion}'",
                            "solution": "Usar una descripción única",
                            "field": "descripcion",
                        }
                    ],
                }
            )

        seccion.descripcion = descripcion
        seccion.save()

        if bodega_anterior_id != bodega_id:
            PosKdsGrupoSeccion.objects.filter(seccion=seccion).update(
                bodega_id=bodega_id
            )

        # Validar y agregar grupos
        if grupos_adicionados:
            KdsSeccionService.validate_grupos_existen(grupos_adicionados)
            KdsSeccionService.validate_grupos_activos(grupos_adicionados)
            KdsSeccionService.validate_grupos_no_asociados_a_otra_seccion(
                grupos_adicionados,
                bodega_id=bodega_id,
                exclude_seccion_id=seccion_id,
            )
            for grupo_id in grupos_adicionados:
                # PosKdsGrupoSeccion permite múltiples grupos por seccion,
                # por eso el lookup debe incluir también grupo_id.
                asociacion, created = PosKdsGrupoSeccion.objects.get_or_create(
                    seccion=seccion,
                    grupo_id=grupo_id,
                    defaults={"bodega_id": bodega_id},
                )
                if not created and asociacion.bodega_id != bodega_id:
                    asociacion.bodega_id = bodega_id
                    asociacion.save(update_fields=["bodega_id"])

        # Remover grupos
        if grupos_removidos:
            PosKdsGrupoSeccion.objects.filter(
                seccion=seccion, grupo_id__in=grupos_removidos
            ).delete()

        # Precarga para evitar consultas extra al serializar.
        seccion = (
            PosKdsSeccion.objects.select_related("bodega")
            .prefetch_related("grupos_seccion__grupo")
            .get(id=seccion.id)
        )
        return {
            "message": "Sección modificada exitosamente",
            "data": KdsSeccionService._build_response_data(seccion),
        }

    @staticmethod
    def delete_seccion(user, seccion_id: int) -> dict:
        """Eliminar sección KDS (las asociaciones se eliminan por CASCADE)."""
        KdsSeccionService.validate_permissions(user, "delete")

        try:
            seccion = PosKdsSeccion.objects.get(id=seccion_id)
        except PosKdsSeccion.DoesNotExist:
            raise KdsSeccionNotFoundError()

        data = KdsSeccionService._build_response_data(seccion)
        seccion.delete()
        return {
            "message": "Sección eliminada exitosamente",
            "data": data,
        }

    @staticmethod
    def delete_all_secciones(user, request=None) -> dict:
        """Eliminar masivamente secciones KDS."""
        KdsSeccionService.validate_permissions(user, "delete")

        total = PosKdsSeccion.objects.count()
        if total == 0:
            return {
                "message": "Secciones eliminadas exitosamente",
                "data": {"eliminados": 0, "no_eliminados": 0},
            }

        # Para KDS: eliminamos todas (las asociaciones van en CASCADE)
        # "En uso" según spec: no aplica igual que otros modelos
        eliminados = PosKdsSeccion.objects.count()
        PosKdsSeccion.objects.all().delete()

        return {
            "message": "Secciones eliminadas exitosamente",
            "data": {"eliminados": eliminados, "no_eliminados": 0},
        }

    @staticmethod
    def list_secciones(
        user,
        search: str | None = None,
        grupo_id: int | str | None = None,
        activo: bool | str | None = None,
        bodega_id: int | str | None = None,
    ) -> dict:
        """Listar todas las secciones KDS."""
        KdsSeccionService.validate_permissions(user, "read")
        qs = PosKdsSeccion.objects.all()
        bodega_origen = bodega_id
        if bodega_origen is None or str(bodega_origen).strip() == "":
            bodega_origen = resolve_tenant_bodega_id_for_user(user)

        if bodega_origen is not None and str(bodega_origen).strip() != "":
            try:
                bodega_id_int = int(bodega_origen)
            except (TypeError, ValueError):
                bodega_id_int = None
            if bodega_id_int is not None:
                qs = qs.filter(bodega_id=bodega_id_int)
        if search is not None and str(search).strip():
            search_norm = str(search).strip()
            qs = qs.filter(descripcion__icontains=search_norm)
        if grupo_id is not None and str(grupo_id).strip() != "":
            try:
                grupo_id_int = int(grupo_id)
            except (TypeError, ValueError):
                grupo_id_int = None
            if grupo_id_int is not None:
                qs = qs.filter(grupos_seccion__grupo_id=grupo_id_int)
        if activo is not None and str(activo).strip() != "":
            from ewoa.pos.utils.coercion import coerce_bool_param

            qs = qs.filter(activo=coerce_bool_param(activo))

        secciones = (
            qs.select_related("bodega")
            .prefetch_related("grupos_seccion__grupo")
            .distinct()
        )
        data = [KdsSeccionService._build_response_data(s) for s in secciones]

        return {"message": "Secciones KDS", "data": data}

    @staticmethod
    def get_seccion_by_id(user, seccion_id: int) -> dict:
        """Obtener sección KDS por ID."""
        KdsSeccionService.validate_permissions(user, "read")

        try:
            seccion = (
                PosKdsSeccion.objects.select_related("bodega")
                .prefetch_related("grupos_seccion__grupo")
                .get(id=seccion_id)
            )
        except PosKdsSeccion.DoesNotExist:
            raise KdsSeccionNotFoundError()

        return {
            "message": "Info Sección KDS",
            "data": KdsSeccionService._build_response_data(seccion),
        }
