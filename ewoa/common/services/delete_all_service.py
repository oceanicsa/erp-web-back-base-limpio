"""
Servicio genérico para eliminación masiva de registros de forma segura.

Este servicio detecta automáticamente todas las relaciones de un modelo
y solo elimina los registros que no están siendo usados por otras tablas.
"""

import logging
from typing import Any, Dict, List, Set, Tuple

from django.contrib.auth.models import AbstractUser
from django.db import models
from rest_framework.request import Request

from ewoa.audit.utils import create_log_manual
from ewoa.common.errors.errores_generales import AccionInvalidaError

logger = logging.getLogger(__name__)


class DeleteAllService:
    """Servicio genérico para eliminación masiva segura de registros"""

    @staticmethod
    def _get_related_fields(
        model_class: models.Model,
    ) -> List[Tuple[str, models.Model]]:
        """
        Obtiene todos los campos relacionados que apuntan hacia este modelo.

        Args:
            model_class: Clase del modelo Django

        Returns:
            Lista de tuplas (field_name, related_model)
        """
        related_fields = []

        for field in model_class._meta.get_fields():
            if field.is_relation:
                if hasattr(field, "remote_field") and field.remote_field:
                    # Relación inversa (ForeignKey desde otro modelo hacia este)
                    if field.one_to_many or field.one_to_one:
                        related_model = field.related_model
                        field_name = field.remote_field.name
                        related_fields.append((field_name, related_model))

                elif hasattr(field, "related_model"):
                    # Relación directa many-to-many
                    if field.many_to_many:
                        related_model = field.related_model
                        # Para M2M, necesitamos el campo inverso
                        for reverse_field in related_model._meta.get_fields():
                            if (
                                reverse_field.is_relation
                                and reverse_field.related_model == model_class
                            ):
                                field_name = reverse_field.name
                                related_fields.append((field_name, related_model))
                                break

        return related_fields

    @staticmethod
    def get_records_in_use(model_class: models.Model) -> Set[int]:
        """
        Obtener IDs de registros que están siendo usados por cualquier relación.

        Args:
            model_class: Clase del modelo Django

        Returns:
            Set de IDs de registros que están en uso
        """
        records_en_uso = set()

        try:
            related_fields = DeleteAllService._get_related_fields(model_class)

            for field_name, related_model in related_fields:
                try:
                    # Obtener IDs que tienen registros relacionados
                    filter_kwargs = {f"{field_name}__isnull": False}

                    used_ids = (
                        related_model.objects.filter(**filter_kwargs)
                        .values_list(field_name, flat=True)
                        .distinct()
                    )

                    records_en_uso.update(used_ids)

                except Exception as e:
                    logger.warning(
                        f"Error al verificar relación {field_name} en {related_model}: {str(e)}"
                    )
                    continue

            return records_en_uso

        except Exception as e:
            logger.error(
                f"Error al obtener registros en uso para {model_class}: {str(e)}"
            )
            return set()

    @staticmethod
    def delete_all_safe(
        model_class: models.Model,
        user: AbstractUser,
        permission_name: str,
        model_name_plural: str = None,
        request: Request = None,
    ) -> Dict[str, Any]:
        """
        Eliminar todos los registros de forma segura.

        Args:
            model_class: Clase del modelo Django
            user: Usuario que ejecuta la acción
            permission_name: Nombre del permiso requerido
            model_name_plural: Nombre plural del modelo (opcional)
            request: Request

        Returns:
            Diccionario con el resultado de la eliminación
        """
        try:
            # Validar permisos
            if not user.has_perm(permission_name):
                raise AccionInvalidaError("delete_all")

            # Contar registros antes de eliminar
            total_records = model_class.objects.count()

            if total_records == 0:
                return {
                    "message": f"No hay {model_name_plural or model_class._meta.verbose_name_plural} para eliminar",
                    "data": {"eliminados": 0, "no_eliminados": 0},
                }

            # Identificar registros que están en uso
            records_en_uso_ids = DeleteAllService.get_records_in_use(model_class)
            no_eliminados = len(records_en_uso_ids)

            # Eliminar solo los registros que NO están en uso
            records_eliminables = model_class.objects.exclude(id__in=records_en_uso_ids)
            eliminados = records_eliminables.count()

            records_eliminables.delete()

            create_log_manual(
                request=request,
                action_description=f"Eliminación masiva de {model_name_plural or model_class._meta.verbose_name_plural}",
                additional_data={
                    "tipo_accion": f"eliminacion_masiva_{model_name_plural or model_class._meta.verbose_name_plural}",
                    "user_id": request.user.id,
                    "username": request.user.username,
                    "eliminados": eliminados,
                    "no_eliminados": no_eliminados,
                },
            )

            return {
                "message": f"{model_name_plural or model_class._meta.verbose_name_plural} eliminados exitosamente",
                "data": {
                    "eliminados": eliminados,
                    "no_eliminados": no_eliminados,
                },
            }

        except Exception as e:
            raise Exception(
                f"Error al eliminar {model_name_plural or model_class._meta.verbose_name_plural}: {str(e)}"
            )

    @staticmethod
    def is_record_in_use(model_class: models.Model, record_id: int) -> bool:
        """
        Verificar si un registro específico está siendo usado.

        Args:
            model_class: Clase del modelo Django
            record_id: ID del registro a verificar

        Returns:
            True si el registro está en uso, False en caso contrario
        """
        try:
            record = model_class.objects.get(id=record_id)

            # Obtener todas las relaciones del modelo
            for field in record._meta.get_fields():
                if field.is_relation and not field.many_to_one:
                    # Es una relación one-to-many o many-to-many
                    related_manager = getattr(record, field.name)
                    if hasattr(related_manager, "exists") and related_manager.exists():
                        return True
            return False
        except model_class.DoesNotExist:
            return False
