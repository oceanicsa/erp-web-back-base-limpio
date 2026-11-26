"""
Servicios para el modelo DianIbuaImpuesto (Cabecera)
"""
from django.utils.translation import gettext as _

import logging
from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import models, transaction

from ewoa.core.tenant_transaction import resolve_tenant_db_alias

logger = logging.getLogger(__name__)

from django.db import IntegrityError

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_ibua_cabecera import (
    IbuaCabeceraCreateError,
    IbuaCabeceraDeleteError,
    IbuaCabeceraDuplicateError,
    IbuaCabeceraInUseError,
    IbuaCabeceraNotFoundError,
    IbuaCabeceraPermissionError,
    IbuaCabeceraRequiredFieldError,
    IbuaCabeceraUpdateError,
    IbuaCabeceraValidationError,
)
from ewoa.inventory.models.productos import PapProducto, Producto
from ewoa.inventory.models.tasa_impuestos import DianIbuaImpuesto, DianIbuaTarifa
from ewoa.inventory.serializers.tasa_impuestos import DianIbuaImpuestoSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class IbuaCabeceraService:
    """Servicio para manejar la lógica de negocio de DianIbuaImpuesto"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise IbuaCabeceraPermissionError()

        permission_map = {
            "create": "inventory.add_dianibuaimpuesto",
            "read": "inventory.view_dianibuaimpuesto",
            "update": "inventory.change_dianibuaimpuesto",
            "delete": "inventory.delete_dianibuaimpuesto",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise IbuaCabeceraPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        if not data.get("descripcion"):
            raise IbuaCabeceraRequiredFieldError("descripcion")
        if data.get("orden") is None:
            raise IbuaCabeceraRequiredFieldError("orden")

    @staticmethod
    def validate_orden_range(data: Dict[str, Any]) -> None:
        """Validar rango del orden (mínimo 1)"""
        orden = data.get("orden")
        if orden is not None:
            try:
                orden_int = int(orden)
                if orden_int < 1:
                    raise IbuaCabeceraValidationError(
                        "El orden debe ser mayor o igual a 1"
                    )
            except (ValueError, TypeError):
                raise IbuaCabeceraValidationError(
                    _("El orden debe ser un número válido")
                )

    @staticmethod
    def validate_descripcion_length(data: Dict[str, Any]) -> str | None:
        """
        Validar longitud de la descripción (máximo 250 caracteres).
        Retorna la descripción truncada si es necesario, o None si no hay cambios.
        """
        descripcion = data.get("descripcion")
        if descripcion and len(descripcion) > 250:
            return descripcion[:250]
        return None

    @staticmethod
    def validate_tarifa_exists(tarifa_id: int) -> None:
        """Validar que la tarifa IBUA cabecera existe."""
        if not DianIbuaImpuesto.objects.filter(id=tarifa_id).exists():
            raise IbuaCabeceraNotFoundError()

    @staticmethod
    def validate_unique_descripcion(
        data: Dict[str, Any], exclude_id: int = None
    ) -> None:
        """Validar que la descripción sea única"""
        descripcion = data.get("descripcion")

        if descripcion:
            queryset = DianIbuaImpuesto.objects.filter(descripcion__iexact=descripcion)
            if exclude_id:
                queryset = queryset.exclude(id=exclude_id)
            if queryset.exists():
                raise IbuaCabeceraDuplicateError(
                    "descripcion", message="Ya existe tarifa IBUA con esta descripción"
                )

    @staticmethod
    def validate_unique_orden(data: Dict[str, Any], exclude_id: int = None) -> None:
        """Validar que el orden sea único, excluyendo el registro actual si se proporciona"""
        orden = data.get("orden")

        if orden is not None:
            try:
                orden_int = int(orden)
                queryset = DianIbuaImpuesto.objects.filter(orden=orden_int)
                if exclude_id:
                    queryset = queryset.exclude(id=exclude_id)
                if queryset.exists():
                    raise IbuaCabeceraDuplicateError(
                        "orden",
                        message=f"Ya existe una tarifa IBUA con el orden {orden_int}",
                    )
            except (ValueError, TypeError):
                # Si el orden no es un número válido, la validación de rango lo capturará
                pass

    @staticmethod
    def get_next_orden() -> int:
        """Obtener el siguiente orden disponible"""
        last_orden = DianIbuaImpuesto.objects.aggregate(max_orden=models.Max("orden"))[
            "max_orden"
        ]
        return (last_orden or 0) + 1

    @staticmethod
    def handle_orden_assignment(data: Dict[str, Any]) -> None:
        """Manejar la asignación de orden (consecutivo o desplazamiento)"""
        orden = data.get("orden")

        if not orden or orden == 0:
            data["orden"] = IbuaCabeceraService.get_next_orden()
        else:
            existing = DianIbuaImpuesto.objects.filter(orden=orden).first()
            if existing:
                # Desplazar todos los registros con orden >= orden_nuevo
                # IMPORTANTE: Actualizar en orden DESCENDENTE para evitar conflictos
                registros_a_desplazar = DianIbuaImpuesto.objects.filter(
                    orden__gte=orden
                ).order_by(
                    "-orden"
                )  # Orden descendente

                logger.info(
                    f"[handle_orden_assignment] Desplazando registros para orden {orden}, "
                    f"IDs: {list(registros_a_desplazar.values_list('id', flat=True))}"
                )

                # Actualizar uno por uno en orden descendente para evitar conflictos
                for registro in registros_a_desplazar:
                    nuevo_orden = registro.orden + 1
                    logger.info(
                        f"[handle_orden_assignment] Desplazando registro {registro.id} "
                        f"de orden {registro.orden} a orden {nuevo_orden}"
                    )
                    DianIbuaImpuesto.objects.filter(id=registro.id).update(
                        orden=nuevo_orden
                    )

    @staticmethod
    def create_tarifa_ibua_cabecera(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """Crear nueva tarifa IBUA cabecera."""
        try:
            IbuaCabeceraService.validate_permissions(user, "create")

            IbuaCabeceraService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            truncated_descripcion = IbuaCabeceraService.validate_descripcion_length(
                data
            )
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion
            IbuaCabeceraService.validate_orden_range(data)
            IbuaCabeceraService.validate_unique_descripcion(data)
            IbuaCabeceraService.handle_orden_assignment(data)

            if not serializer.is_valid():
                raise IbuaCabeceraValidationError(serializer.errors)

            tarifa_ibua = serializer.save()

            response_serializer = DianIbuaImpuestoSerializer(tarifa_ibua)
            response_data = response_serializer.data

            return {"message": "Tarifa IBUA creada exitosamente", "data": response_data}

        except (
            IbuaCabeceraPermissionError,
            IbuaCabeceraRequiredFieldError,
            IbuaCabeceraValidationError,
            IbuaCabeceraDuplicateError,
        ):
            raise
        except Exception as e:
            raise IbuaCabeceraCreateError(str(e))

    @staticmethod
    def handle_orden_update(
        data: Dict[str, Any], tarifa_actual: DianIbuaImpuesto
    ) -> None:
        """
        Manejar la actualización de orden con desplazamiento.
        Si el orden indicado ya existe, desplaza los siguientes (incrementa en 1).
        """
        orden = data.get("orden")

        if orden:
            try:
                orden_int = int(orden)
                orden_anterior = tarifa_actual.orden

                logger.info(
                    f"[handle_orden_update] Inicio - ID: {tarifa_actual.id}, "
                    f"Orden anterior: {orden_anterior}, Orden nuevo: {orden_int}"
                )

                # Solo procesar si el orden está cambiando
                if orden_int != orden_anterior:
                    # Verificar si el orden nuevo ya existe
                    orden_existe = (
                        DianIbuaImpuesto.objects.filter(orden=orden_int)
                        .exclude(id=tarifa_actual.id)
                        .exists()
                    )

                    logger.info(
                        f"[handle_orden_update] Orden {orden_int} existe: {orden_existe}"
                    )

                    if orden_existe:
                        # Calcular cuántos registros se van a desplazar
                        cantidad_a_desplazar = (
                            DianIbuaImpuesto.objects.filter(orden__gte=orden_int)
                            .exclude(id=tarifa_actual.id)
                            .count()
                        )

                        # Obtener el máximo orden actual
                        max_orden = (
                            DianIbuaImpuesto.objects.aggregate(
                                max_orden=models.Max("orden")
                            )["max_orden"]
                            or 0
                        )

                        # Calcular el orden máximo que resultará después del desplazamiento
                        # El orden máximo después del desplazamiento será:
                        # max_orden + cantidad_a_desplazar (cada registro se incrementa en 1)
                        orden_max_despues_desplazamiento = (
                            max_orden + cantidad_a_desplazar
                        )

                        # El orden temporal debe estar fuera del rango que se desplazará
                        # Usamos orden_max_despues_desplazamiento + 1 para estar seguro
                        orden_temporal = orden_max_despues_desplazamiento + 1

                        logger.info(
                            f"[handle_orden_update] Max orden: {max_orden}, "
                            f"Cantidad a desplazar: {cantidad_a_desplazar}, "
                            f"Orden max después desplazamiento: {orden_max_despues_desplazamiento}, "
                            f"Orden temporal: {orden_temporal}"
                        )

                        # Verificar órdenes antes del movimiento temporal
                        ordenes_antes = list(
                            DianIbuaImpuesto.objects.values_list("id", "orden")
                        )
                        logger.info(
                            f"[handle_orden_update] Órdenes antes movimiento temporal: {ordenes_antes}"
                        )

                        DianIbuaImpuesto.objects.filter(id=tarifa_actual.id).update(
                            orden=orden_temporal
                        )
                        # Refrescar la instancia para reflejar el cambio
                        tarifa_actual.refresh_from_db()

                        logger.info(
                            f"[handle_orden_update] Registro {tarifa_actual.id} movido a orden temporal {orden_temporal}"
                        )

                        # Verificar órdenes antes del desplazamiento
                        ordenes_antes_desplazamiento = list(
                            DianIbuaImpuesto.objects.values_list("id", "orden")
                        )
                        logger.info(
                            f"[handle_orden_update] Órdenes antes desplazamiento: {ordenes_antes_desplazamiento}"
                        )

                        # Desplazar todos los registros con orden >= orden_nuevo
                        # (excluyendo el registro actual) incrementándolos en 1
                        # IMPORTANTE: Actualizar en orden DESCENDENTE para evitar conflictos
                        registros_a_desplazar = (
                            DianIbuaImpuesto.objects.filter(orden__gte=orden_int)
                            .exclude(id=tarifa_actual.id)
                            .order_by("-orden")  # Orden descendente
                        )

                        ids_a_desplazar = list(
                            registros_a_desplazar.values_list("id", flat=True)
                        )
                        logger.info(
                            f"[handle_orden_update] IDs a desplazar (orden >= {orden_int}, excluyendo {tarifa_actual.id}): {ids_a_desplazar}"
                        )

                        # Actualizar uno por uno en orden descendente para evitar conflictos
                        for registro in registros_a_desplazar:
                            nuevo_orden = registro.orden + 1
                            logger.info(
                                f"[handle_orden_update] Desplazando registro {registro.id} "
                                f"de orden {registro.orden} a orden {nuevo_orden}"
                            )
                            DianIbuaImpuesto.objects.filter(id=registro.id).update(
                                orden=nuevo_orden
                            )

                        # Verificar órdenes después del desplazamiento
                        ordenes_despues = list(
                            DianIbuaImpuesto.objects.values_list("id", "orden")
                        )
                        logger.info(
                            f"[handle_orden_update] Órdenes después desplazamiento: {ordenes_despues}"
                        )
            except (ValueError, TypeError):
                raise IbuaCabeceraValidationError(
                    _("El orden debe ser un número válido")
                )

    @staticmethod
    def update_tarifa_ibua_cabecera(
        user: "AbstractUser", tarifa_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar tarifa IBUA cabecera existente."""
        try:
            IbuaCabeceraService.validate_permissions(user, "update")
            IbuaCabeceraService.validate_tarifa_exists(tarifa_id)

            IbuaCabeceraService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data.copy()
            truncated_descripcion = IbuaCabeceraService.validate_descripcion_length(
                data
            )
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion
            IbuaCabeceraService.validate_orden_range(data)
            IbuaCabeceraService.validate_unique_descripcion(data, exclude_id=tarifa_id)

            # Obtener el registro actual para comparar el orden
            # Usar select_for_update para evitar condiciones de carrera
            with transaction.atomic(using=resolve_tenant_db_alias(user)):
                tarifa_actual = DianIbuaImpuesto.objects.select_for_update().get(
                    id=tarifa_id
                )
                orden_nuevo = data.get("orden")
                orden_anterior = tarifa_actual.orden

                logger.info(
                    f"[update_tarifa_ibua_cabecera] Inicio transacción - "
                    f"ID: {tarifa_id}, Orden anterior: {orden_anterior}, Orden nuevo: {orden_nuevo}"
                )

                # Verificar estado inicial de todos los registros
                ordenes_iniciales = list(
                    DianIbuaImpuesto.objects.values_list("id", "orden").order_by(
                        "orden"
                    )
                )
                logger.info(
                    f"[update_tarifa_ibua_cabecera] Estado inicial órdenes: {ordenes_iniciales}"
                )

                # Si el orden está cambiando, desplazar primero los registros
                if orden_nuevo is not None and int(orden_nuevo) != orden_anterior:
                    logger.info(
                        f"[update_tarifa_ibua_cabecera] Orden cambia de {orden_anterior} a {orden_nuevo}, "
                        f"iniciando desplazamiento"
                    )

                    # Desplazar los registros para liberar el orden deseado
                    IbuaCabeceraService.handle_orden_update(data, tarifa_actual)
                    # Refrescar la instancia después del desplazamiento
                    tarifa_actual.refresh_from_db()

                    logger.info(
                        f"[update_tarifa_ibua_cabecera] Después desplazamiento, "
                        f"registro actual orden: {tarifa_actual.orden}"
                    )

                    # Verificar órdenes antes de actualizar el registro actual
                    ordenes_antes_update = list(
                        DianIbuaImpuesto.objects.values_list("id", "orden").order_by(
                            "orden"
                        )
                    )
                    logger.info(
                        f"[update_tarifa_ibua_cabecera] Órdenes antes update registro actual: {ordenes_antes_update}"
                    )

                    # Verificar si el orden nuevo está disponible
                    orden_disponible = (
                        not DianIbuaImpuesto.objects.filter(orden=int(orden_nuevo))
                        .exclude(id=tarifa_actual.id)
                        .exists()
                    )
                    logger.info(
                        f"[update_tarifa_ibua_cabecera] Orden {orden_nuevo} disponible: {orden_disponible}"
                    )

                    # Actualizar directamente el orden en la base de datos
                    # para evitar problemas de validación del serializer
                    DianIbuaImpuesto.objects.filter(id=tarifa_actual.id).update(
                        orden=int(orden_nuevo)
                    )
                    tarifa_actual.refresh_from_db()

                    logger.info(
                        f"[update_tarifa_ibua_cabecera] Registro actual actualizado a orden {tarifa_actual.orden}"
                    )

                    # Verificar órdenes después de actualizar
                    ordenes_despues_update = list(
                        DianIbuaImpuesto.objects.values_list("id", "orden").order_by(
                            "orden"
                        )
                    )
                    logger.info(
                        f"[update_tarifa_ibua_cabecera] Órdenes después update registro actual: {ordenes_despues_update}"
                    )

                    # Remover el orden de los datos del serializer para evitar validación duplicada
                    data_sin_orden = data.copy()
                    data_sin_orden.pop("orden", None)
                else:
                    logger.info(
                        f"[update_tarifa_ibua_cabecera] Orden no cambia o es None, "
                        f"no se realiza desplazamiento"
                    )
                    data_sin_orden = data

                # Crear un nuevo serializer con los datos actualizados
                # (sin el orden si ya fue actualizado directamente)
                updated_serializer = DianIbuaImpuestoSerializer(
                    instance=tarifa_actual, data=data_sin_orden, partial=True
                )

                logger.info(
                    f"[update_tarifa_ibua_cabecera] Datos serializer: {data_sin_orden}, "
                    f"Instancia orden: {tarifa_actual.orden}"
                )

                if not updated_serializer.is_valid():
                    logger.error(
                        f"[update_tarifa_ibua_cabecera] Serializer inválido: {updated_serializer.errors}"
                    )
                    raise IbuaCabeceraValidationError(updated_serializer.errors)

                logger.info(f"[update_tarifa_ibua_cabecera] Guardando serializer...")
                tarifa_ibua = updated_serializer.save()

                logger.info(
                    f"[update_tarifa_ibua_cabecera] Guardado exitoso, orden final: {tarifa_ibua.orden}"
                )

            response_serializer = DianIbuaImpuestoSerializer(tarifa_ibua)
            response_data = response_serializer.data

            return {
                "message": "Tarifa IBUA modificada exitosamente",
                "data": response_data,
            }

        except (
            IbuaCabeceraPermissionError,
            IbuaCabeceraNotFoundError,
            IbuaCabeceraRequiredFieldError,
            IbuaCabeceraValidationError,
            IbuaCabeceraDuplicateError,
        ):
            raise
        except Exception as e:
            raise IbuaCabeceraUpdateError(str(e))

    @staticmethod
    def renumber_orden_after_delete(deleted_orden: int) -> None:
        """
        Re-numerar el orden después de eliminar una tarifa.
        Actualiza los registros con orden > deleted_orden, decrementándolos en 1.
        """
        # Obtener registros a re-numerar en orden ASCENDENTE para evitar conflictos
        registros_a_renumerar = DianIbuaImpuesto.objects.filter(
            orden__gt=deleted_orden
        ).order_by(
            "orden"
        )  # Orden ascendente (de menor a mayor)

        logger.info(
            f"[renumber_orden_after_delete] Re-numerando registros después de eliminar orden {deleted_orden}, "
            f"IDs: {list(registros_a_renumerar.values_list('id', flat=True))}"
        )

        # Actualizar uno por uno en orden ascendente para evitar conflictos
        for registro in registros_a_renumerar:
            nuevo_orden = registro.orden - 1
            logger.info(
                f"[renumber_orden_after_delete] Re-numerando registro {registro.id} "
                f"de orden {registro.orden} a orden {nuevo_orden}"
            )
            DianIbuaImpuesto.objects.filter(id=registro.id).update(orden=nuevo_orden)

    @staticmethod
    def delete_tarifa_ibua_cabecera(
        user: "AbstractUser", tarifa_id: int
    ) -> Dict[str, Any]:
        """Eliminar tarifa IBUA cabecera."""
        try:
            IbuaCabeceraService.validate_permissions(user, "delete")
            IbuaCabeceraService.validate_tarifa_exists(tarifa_id)

            tarifa_ibua = DianIbuaImpuesto.objects.get(id=tarifa_id)

            # Verificar si hay tarifas IBUA (DianIbuaTarifa) que usen este rango
            tarifas_ibua = DianIbuaTarifa.objects.filter(ibua_rango_gramo=tarifa_ibua)
            if tarifas_ibua.exists():
                logger.info(
                    f"[delete_tarifa_ibua_cabecera] Tarifa IBUA cabecera {tarifa_id} "
                    f"tiene {tarifas_ibua.count()} tarifas IBUA asociadas"
                )
                raise IbuaCabeceraInUseError(
                    detail={
                        "message": "La tarifa IBUA cabecera está siendo usada por tarifas IBUA",
                        "errors": [
                            {
                                "code": "TARIBU_009",
                                "message": "La tarifa IBUA cabecera está siendo usada por tarifas IBUA",
                                "solution": "Elimine primero las tarifas IBUA asociadas",
                                "field": "campo",
                            }
                        ],
                    }
                )

            # Verificar si hay productos que usen tarifas IBUA que referencien este rango
            productos_con_tarifa = Producto.objects.filter(
                tarifa_ibua__ibua_rango_gramo=tarifa_ibua
            )
            if productos_con_tarifa.exists():
                logger.info(
                    f"[delete_tarifa_ibua_cabecera] Tarifa IBUA cabecera {tarifa_id} "
                    f"está siendo usada por {productos_con_tarifa.count()} productos"
                )
                raise IbuaCabeceraInUseError()

            # Verificar si hay pap productos que usen tarifas IBUA que referencien este rango
            pap_productos_con_tarifa = PapProducto.objects.filter(
                tarifa_ibua__ibua_rango_gramo=tarifa_ibua
            )
            if pap_productos_con_tarifa.exists():
                logger.info(
                    f"[delete_tarifa_ibua_cabecera] Tarifa IBUA cabecera {tarifa_id} "
                    f"está siendo usada por {pap_productos_con_tarifa.count()} pap productos"
                )
                raise IbuaCabeceraInUseError()

            orden_eliminado = tarifa_ibua.orden

            try:
                tarifa_ibua.delete()
            except IntegrityError as e:
                # Capturar errores de integridad y convertirlos en errores más amigables
                logger.error(
                    f"[delete_tarifa_ibua_cabecera] Error de integridad al eliminar: {str(e)}"
                )
                raise IbuaCabeceraInUseError(
                    detail={
                        "message": "No se puede eliminar la tarifa IBUA cabecera porque está siendo usada",
                        "errors": [
                            {
                                "code": "TARIBU_009",
                                "message": "No se puede eliminar la tarifa IBUA cabecera porque está siendo usada",
                                "solution": "Verifique que no haya productos o tarifas IBUA asociadas",
                                "field": "campo",
                            }
                        ],
                    }
                )

            IbuaCabeceraService.renumber_orden_after_delete(orden_eliminado)

            return {
                "message": "Tarifa IBUA eliminada exitosamente",
                "data": {
                    "id": tarifa_id,
                },
            }

        except (
            IbuaCabeceraPermissionError,
            IbuaCabeceraNotFoundError,
            IbuaCabeceraInUseError,
        ):
            raise
        except IntegrityError as e:
            # Capturar errores de integridad no capturados anteriormente
            logger.error(f"[delete_tarifa_ibua_cabecera] Error de integridad: {str(e)}")
            raise IbuaCabeceraInUseError(
                detail={
                    "message": "No se puede eliminar la tarifa IBUA cabecera porque está siendo usada",
                    "errors": [
                        {
                            "code": "TARIBU_009",
                            "message": "No se puede eliminar la tarifa IBUA cabecera porque está siendo usada",
                            "solution": "Verifique que no haya productos o tarifas IBUA asociadas",
                            "field": "campo",
                        }
                    ],
                }
            )
        except Exception as e:
            raise IbuaCabeceraDeleteError(str(e))

    @staticmethod
    def get_tarifa_ibua_cabecera_by_id(
        user: "AbstractUser", tarifa_id: int
    ) -> DianIbuaImpuesto:
        """Obtener tarifa IBUA cabecera por ID."""
        try:
            IbuaCabeceraService.validate_permissions(user, "read")
            IbuaCabeceraService.validate_tarifa_exists(tarifa_id)
            return DianIbuaImpuesto.objects.get(id=tarifa_id)
        except (IbuaCabeceraPermissionError, IbuaCabeceraNotFoundError):
            raise
        except Exception as e:
            raise IbuaCabeceraValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todos las tarifas IBUA usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=DianIbuaImpuesto,
                user=request.user,
                permission_name="inventory.delete_dianibuaimpuesto",
                model_name_plural="tarifas IBUA",
                request=request,
            )

            return result

        except Exception as e:
            raise IbuaCabeceraDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tarifas IBUA en uso e intente nuevamente",
            )
