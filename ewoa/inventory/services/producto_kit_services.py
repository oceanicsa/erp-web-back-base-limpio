"""
Servicios para el modelo KitComponente
"""

from typing import TYPE_CHECKING, Any, Dict

from django.db import transaction

from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_producto_kit import (
    KitComponenteAlreadyExistsError,
    KitComponenteCreateError,
    KitComponenteForeignKeyError,
    KitComponenteNotFoundError,
    KitComponentePermissionError,
    KitComponenteRequiredFieldError,
    KitComponenteUpdateError,
    KitComponenteValidationError,
)
from ewoa.inventory.models.productos import KitComponente, Producto
from ewoa.inventory.services.kit_costo_services import KitCostoService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class KitComponenteService:
    """Servicio para manejar KitComponente"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario"""
        if not user.has_perm(f"inventory.{action}_KitComponente"):
            raise KitComponentePermissionError(action=action)

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        required_fields = ["producto_kit", "componentes"]

        for field in required_fields:
            if field not in data or data[field] is None:
                raise KitComponenteRequiredFieldError(campo=field)

        # Validar componentes
        componentes = data.get("componentes", [])
        if not isinstance(componentes, list) or len(componentes) == 0:
            raise KitComponenteRequiredFieldError(
                campo="componentes",
                detail="Debe proporcionar al menos un componente",
            )

        # Validar cada componente
        for i, componente in enumerate(componentes):
            if not isinstance(componente, dict):
                raise KitComponenteRequiredFieldError(
                    campo=f"componentes[{i}]",
                    detail="Cada componente debe ser un objeto",
                )

            required_componente_fields = ["producto_componente", "cantidad"]
            for field in required_componente_fields:
                if field not in componente or componente[field] is None:
                    raise KitComponenteRequiredFieldError(
                        campo=f"componentes[{i}].{field}",
                    )

    @staticmethod
    def validate_foreign_keys(data: Dict[str, Any]) -> None:
        """Validar claves foráneas"""
        producto_kit_id = data.get("producto_kit")

        try:
            producto_kit = Producto.objects.get(id=producto_kit_id)
            if not producto_kit.activo:
                raise KitComponenteValidationError(
                    campo="producto_kit",
                    mensaje="El producto kit debe estar activo",
                    solucion="Seleccione un producto activo para el kit",
                )
        except Producto.DoesNotExist:
            raise KitComponenteForeignKeyError(campo="producto_kit")

        # Validar componentes
        componentes = data.get("componentes", [])
        for i, componente in enumerate(componentes):
            producto_componente_id = componente.get("producto_componente")

            try:
                producto_componente = Producto.objects.get(id=producto_componente_id)
                if not producto_componente.activo:
                    raise KitComponenteValidationError(
                        campo=f"componentes[{i}].producto_componente",
                        mensaje="El producto componente debe estar activo",
                        solucion="Seleccione un producto activo para el componente",
                    )
            except Producto.DoesNotExist:
                raise KitComponenteForeignKeyError(
                    campo=f"componentes[{i}].producto_componente"
                )

    @staticmethod
    def validate_unique_fields(data: Dict[str, Any]) -> None:
        """Validar campos únicos"""
        producto_kit_id = data.get("producto_kit")
        componentes = data.get("componentes", [])

        # Verificar que no exista ya un kit con este producto_kit
        if KitComponente.objects.filter(producto_kit_id=producto_kit_id).exists():
            raise KitComponenteAlreadyExistsError(kit_id=producto_kit_id)

        # Verificar unicidad de componentes para este kit
        for componente in componentes:
            producto_componente_id = componente.get("producto_componente")
            if KitComponente.objects.filter(
                producto_kit_id=producto_kit_id,
                producto_componente_id=producto_componente_id,
            ).exists():
                raise KitComponenteValidationError(
                    campo="componentes",
                    mensaje=f"Ya existe un componente con producto_componente {producto_componente_id} para este kit",
                    solucion="Cada componente debe ser único para el kit",
                )

    @staticmethod
    def _validate_componente_business_rules(
        producto_kit_id: int,
        producto_componente_id: int,
        cantidad: float,
        campo_prefix: str = "",
    ) -> None:
        """Validaciones de negocio comunes para componentes"""
        if producto_componente_id == producto_kit_id:
            raise KitComponenteValidationError(
                campo=f"{campo_prefix}producto_componente",
                mensaje="Un kit no puede ser su propio componente",
                solucion="Seleccione un componente diferente al producto kit",
            )

        if cantidad <= 0:
            raise KitComponenteValidationError(
                campo=f"{campo_prefix}cantidad",
                mensaje="La cantidad debe ser mayor a cero",
                solucion="Proporcione una cantidad válida mayor a cero",
            )

    @staticmethod
    def validate_business_rules(data: Dict[str, Any]) -> None:
        """Validar reglas de negocio"""
        producto_kit_id = data.get("producto_kit")
        componentes = data.get("componentes", [])

        # Obtener el producto kit
        producto_kit = Producto.objects.get(id=producto_kit_id)

        # Regla: El producto_kit_id DEBE estar marcado como kit
        if not producto_kit.es_kit:
            raise KitComponenteValidationError(
                campo="producto_kit",
                mensaje="El producto debe estar marcado como kit",
                solucion="Seleccione un producto que esté marcado como kit",
            )

        # Validar cada componente usando el método común
        for i, componente in enumerate(componentes):
            producto_componente_id = componente.get("producto_componente")
            cantidad = componente.get("cantidad")

            KitComponenteService._validate_componente_business_rules(
                producto_kit_id=producto_kit_id,
                producto_componente_id=producto_componente_id,
                cantidad=cantidad,
                campo_prefix=f"componentes[{i}].",
            )

    @staticmethod
    @transaction.atomic
    def create_producto_kit(
        user: "AbstractUser",
        serializer,
    ) -> Dict[str, Any]:
        """Crear nuevo kit con componentes"""
        try:
            KitComponenteService.validate_permissions(user, "add")

            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data

            KitComponenteService.validate_required_fields(data)
            KitComponenteService.validate_unique_fields(data)
            KitComponenteService.validate_foreign_keys(data)
            KitComponenteService.validate_business_rules(data)

            producto_kit_id = data["producto_kit"]
            componentes_data = data["componentes"]

            # Marcar el producto principal como kit
            producto_principal = Producto.objects.get(id=producto_kit_id)
            producto_principal.es_kit = True
            producto_principal.save()

            # Crear los componentes del kit
            for componente_data in componentes_data:
                KitComponente.objects.create(
                    producto_kit_id=producto_kit_id,
                    producto_componente_id=componente_data["producto_componente"],
                    cantidad=componente_data["cantidad"],
                )

            KitCostoService.sincronizar_costo_ultimo_kit(producto_kit_id)

            # Preparar la respuesta
            componentes_response = []
            for componente in KitComponente.objects.filter(
                producto_kit_id=producto_kit_id
            ):
                componentes_response.append(
                    {
                        "componente_id": componente.producto_componente.id,
                        "componente_desc": componente.producto_componente.descripcion,
                        "cantidad": componente.cantidad,
                        "created_at": componente.created_at,
                        "updated_at": componente.updated_at,
                    }
                )

            return {
                "message": "Kit creado exitosamente",
                "data": {
                    "kit_id": producto_principal.id,
                    "kit_desc": producto_principal.descripcion,
                    "componentes": componentes_response,
                },
            }

        except Exception as e:
            raise KitComponenteCreateError(
                mensaje=str(e),
                solucion="Verificar los datos e intente nuevamente",
            )

    @staticmethod
    @transaction.atomic
    def update_componente_kit(
        user: "AbstractUser", componente_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar componente de kit existente"""
        try:
            KitComponenteService.validate_permissions(user, "change")

            # Validar datos del serializer
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data

            # Validar campos requeridos
            KitComponenteService.validate_required_fields_update(data)

            # Obtener el componente existente
            try:
                componente = KitComponente.objects.get(id=componente_id)
            except KitComponente.DoesNotExist:
                raise KitComponenteNotFoundError(
                    mensaje="No se halló el componente",
                    solucion="Verificar el componente no se halla eliminado",
                )

            # Validar que el kit esté activo
            if not componente.producto_kit.activo:
                raise KitComponenteValidationError(
                    mensaje="El kit no está activo",
                    solucion="Solo se pueden modificar componentes de kits activos",
                )

            # Validar reglas de negocio
            KitComponenteService.validate_business_rules_update(data, componente)

            # Guardar datos anteriores para el log
            datos_anteriores = {
                "producto_componente": componente.producto_componente.descripcion,
                "cantidad": str(componente.cantidad),
            }

            # Actualizar el componente
            componente.producto_componente_id = data["producto_componente"]
            componente.cantidad = data["cantidad"]
            componente.save()

            KitCostoService.sincronizar_costo_ultimo_kit(componente.producto_kit_id)

            # Preparar respuesta
            response_data = {
                "id": componente.id,
                "componente_id": componente.producto_componente.id,
                "componente_desc": componente.producto_componente.descripcion,
                "cantidad": componente.cantidad,
                "created_at": componente.created_at,
                "updated_at": componente.updated_at,
            }

            return {
                "message": "Componente de kit modificado exitosamente",
                "data": response_data,
            }

        except (
            KitComponentePermissionError,
            KitComponenteRequiredFieldError,
            KitComponenteNotFoundError,
            KitComponenteValidationError,
            KitComponenteUpdateError,
        ) as e:
            raise
        except Exception as e:
            raise KitComponenteUpdateError(f"Error al actualizar componente: {str(e)}")

    @staticmethod
    def validate_required_fields_update(data: Dict[str, Any]) -> None:
        """Validar campos requeridos para actualización"""
        required_fields = ["producto_componente", "cantidad"]

        for field in required_fields:
            if field not in data or data[field] is None:
                raise KitComponenteRequiredFieldError(
                    campo=field,
                    mensaje=f"Dato es requerido: {field}",
                    solucion="Registre valor para los datos requeridos",
                )

    @staticmethod
    def validate_business_rules_update(
        data: Dict[str, Any], componente: KitComponente
    ) -> None:
        """Validar reglas de negocio para actualización"""
        # Validar que el producto componente exista y esté activo
        try:
            producto_componente = Producto.objects.get(id=data["producto_componente"])
            if not producto_componente.activo:
                raise KitComponenteValidationError(
                    mensaje="El producto componente no está activo",
                    solucion="Solo se pueden usar productos activos como componentes",
                )
        except Producto.DoesNotExist:
            raise KitComponenteValidationError(
                mensaje="El producto componente no existe",
                solucion="Verificar que el producto componente esté registrado",
            )

        # Usar el método común para validaciones de negocio
        KitComponenteService._validate_componente_business_rules(
            producto_kit_id=componente.producto_kit.id,
            producto_componente_id=data["producto_componente"],
            cantidad=data["cantidad"],
        )

        # Validar unicidad (mismo producto no puede estar duplicado en el kit)
        if (
            KitComponente.objects.filter(
                producto_kit=componente.producto_kit,
                producto_componente_id=data["producto_componente"],
            )
            .exclude(id=componente.id)
            .exists()
        ):
            raise KitComponenteValidationError(
                mensaje="El producto ya existe como componente en este kit",
                solucion="Cada producto solo puede aparecer una vez por kit",
            )

    @staticmethod
    @transaction.atomic
    def delete_producto_kit(user: "AbstractUser", kit_id: int) -> Dict[str, Any]:
        """Eliminar kit y sus componentes"""
        try:
            KitComponenteService.validate_permissions(user, "delete")

            try:
                producto_kit = KitComponente.objects.get(id=kit_id)
                producto = producto_kit.producto_kit

            except KitComponente.DoesNotExist:
                raise KitComponenteNotFoundError(kit_id=kit_id, detail="Kit no existe")

            if not producto.es_kit:
                raise KitComponenteValidationError(
                    mensaje=f"El producto {producto.codigo} no es un kit (es_kit={producto.es_kit})",
                    solucion="Solo se pueden eliminar productos que sean kits",
                )

            kit_descripcion = producto.descripcion

            producto_kit.delete()

            producto.es_kit = False
            producto.save()

            return {
                "message": "Kit eliminado exitosamente",
                "data": {"kit_id": kit_id, "kit_desc": kit_descripcion},
            }

        except (
            KitComponentePermissionError,
            KitComponenteNotFoundError,
            KitComponenteValidationError,
        ) as e:
            raise
        except Exception as e:
            raise KitComponenteUpdateError(f"Error al eliminar kit: {str(e)}")

    @staticmethod
    @transaction.atomic
    def delete_componente_kit(
        user: "AbstractUser", componente_id: int
    ) -> Dict[str, Any]:
        """Eliminar componente específico de un kit"""
        try:
            KitComponenteService.validate_permissions(user, "delete")

            # Obtener el componente existente
            try:
                componente = KitComponente.objects.get(id=componente_id)
            except KitComponente.DoesNotExist:
                raise KitComponenteNotFoundError(
                    kit_id=componente_id, detail="No se halló el componente"
                )

            # Guardar datos para el log
            producto_kit_id = componente.producto_kit_id
            producto_componente_id = componente.producto_componente_id
            producto_componente_desc = componente.producto_componente.descripcion

            # Eliminar el componente
            componente.delete()

            # Verificar si era el último componente del kit
            componentes_restantes = KitComponente.objects.filter(
                producto_kit_id=producto_kit_id
            ).count()

            if componentes_restantes == 0:
                # Si era el último componente, desmarcar el producto como kit
                producto_kit = Producto.objects.get(id=producto_kit_id)
                producto_kit.es_kit = False
                producto_kit.save()
            else:
                KitCostoService.sincronizar_costo_ultimo_kit(producto_kit_id)

            return {
                "message": "Componente eliminado exitosamente",
                "data": {
                    "producto_componente_id": producto_componente_id,
                    "producto_componente_desc": producto_componente_desc,
                },
            }

        except (
            KitComponentePermissionError,
            KitComponenteNotFoundError,
        ) as e:
            raise
        except Exception as e:
            raise KitComponenteUpdateError(f"Error al eliminar componente: {str(e)}")

    @staticmethod
    def get_kit_by_id(user: "AbstractUser", kit_id: int) -> Dict[str, Any]:
        """Obtener información de un kit específico"""
        try:
            KitComponenteService.validate_permissions(user, "view")

            # Obtener el producto kit
            try:
                producto_kit = Producto.objects.get(id=kit_id)
            except Producto.DoesNotExist:
                raise KitComponenteNotFoundError(kit_id=kit_id, detail="Kit no existe")

            # Verificar que es un kit
            if not producto_kit.es_kit:
                raise KitComponenteValidationError(
                    mensaje=f"El producto no es un kit {producto_kit.codigo}",
                    solucion="Verificar si no fue eliminado el kit",
                )

            # Obtener componentes del kit
            componentes = KitComponente.objects.filter(
                producto_kit_id=kit_id
            ).select_related("producto_componente")

            componentes_data = []
            for componente in componentes:
                componentes_data.append(
                    {
                        "componente_id": componente.id,
                        "componente_desc": componente.producto_componente.descripcion,
                        "cantidad": componente.cantidad,
                        "created_at": componente.created_at,
                        "updated_at": componente.updated_at,
                    }
                )

            return {
                "message": "Kits",
                "data": {
                    "kit_id": kit_id,
                    "kit_desc": producto_kit.descripcion,
                    "componentes": componentes_data,
                },
            }

        except (
            KitComponentePermissionError,
            KitComponenteNotFoundError,
            KitComponenteValidationError,
        ) as e:
            raise
        except Exception as e:
            raise KitComponenteUpdateError(f"Error al obtener kit: {str(e)}")

    @staticmethod
    @transaction.atomic
    def sync_componentes_kit(
        user: "AbstractUser", kit_id: int, componentes_data: list
    ) -> Dict[str, Any]:
        """
        Sincronizar componentes de un kit.
        Actualiza existentes, crea nuevos y elimina los que no están en la lista.
        """
        try:
            KitComponenteService.validate_permissions(user, "change")

            # Validar que el kit existe y está activo
            try:
                producto_kit = Producto.objects.get(id=kit_id)
            except Producto.DoesNotExist:
                raise KitComponenteNotFoundError(
                    mensaje="El kit no existe",
                    solucion="Verifique que el ID del kit sea correcto",
                )

            if not producto_kit.es_kit:
                eliminados = KitComponente.objects.filter(
                    producto_kit_id=kit_id
                ).delete()[0]
                return {
                    "message": "El producto no es kit; no hay componentes que sincronizar",
                    "data": {
                        "kit_id": producto_kit.id,
                        "kit_desc": producto_kit.descripcion,
                        "componentes": [],
                        "resumen": {
                            "actualizados": 0,
                            "creados": 0,
                            "eliminados": eliminados,
                        },
                    },
                }

            if not producto_kit.activo:
                raise KitComponenteValidationError(
                    mensaje="El kit no está activo",
                    solucion="Solo se pueden modificar componentes de kits activos",
                )

            # Obtener componentes existentes del kit
            componentes_existentes = {
                comp.id: comp
                for comp in KitComponente.objects.filter(producto_kit_id=kit_id)
            }

            # IDs de componentes que vienen en la petición
            componentes_ids_enviados = set()
            componentes_actualizados = []
            componentes_creados = []
            errores = []

            # Procesar cada componente enviado
            for idx, componente_data in enumerate(componentes_data):
                componente_id = componente_data.get("componente_id")
                producto_componente_id = componente_data.get("producto_componente")
                cantidad = componente_data.get("cantidad")

                # Validar campos requeridos
                if not producto_componente_id or cantidad is None:
                    errores.append(
                        f"Componente en posición {idx + 1}: faltan campos requeridos"
                    )
                    continue

                # Validar que el producto componente existe y está activo
                try:
                    producto_componente = Producto.objects.get(
                        id=producto_componente_id
                    )
                    if not producto_componente.activo:
                        errores.append(
                            f"Componente en posición {idx + 1}: el producto componente no está activo"
                        )
                        continue
                except Producto.DoesNotExist:
                    errores.append(
                        f"Componente en posición {idx + 1}: el producto componente no existe"
                    )
                    continue

                # Validar cantidad positiva
                if cantidad <= 0:
                    errores.append(
                        f"Componente en posición {idx + 1}: la cantidad debe ser mayor a cero"
                    )
                    continue

                if componente_id:
                    # Actualizar componente existente
                    if componente_id not in componentes_existentes:
                        errores.append(
                            f"Componente en posición {idx + 1}: el ID {componente_id} no existe en este kit"
                        )
                        continue

                    componente = componentes_existentes[componente_id]
                    componentes_ids_enviados.add(componente_id)

                    # Validar que no haya duplicados (mismo producto_componente en otro componente)
                    otro_componente = (
                        KitComponente.objects.filter(
                            producto_kit_id=kit_id,
                            producto_componente_id=producto_componente_id,
                        )
                        .exclude(id=componente_id)
                        .first()
                    )

                    if otro_componente:
                        errores.append(
                            f"Componente en posición {idx + 1}: ya existe otro componente con el mismo producto"
                        )
                        continue

                    # Actualizar
                    componente.producto_componente_id = producto_componente_id
                    componente.cantidad = cantidad
                    componente.save()
                    componentes_actualizados.append(componente_id)
                else:
                    # Crear nuevo componente
                    # Validar que no exista ya un componente con este producto_componente
                    existe = KitComponente.objects.filter(
                        producto_kit_id=kit_id,
                        producto_componente_id=producto_componente_id,
                    ).exists()

                    if existe:
                        errores.append(
                            f"Componente en posición {idx + 1}: ya existe un componente con este producto"
                        )
                        continue

                    nuevo_componente = KitComponente.objects.create(
                        producto_kit_id=kit_id,
                        producto_componente_id=producto_componente_id,
                        cantidad=cantidad,
                    )
                    componentes_creados.append(nuevo_componente.id)
                    componentes_ids_enviados.add(nuevo_componente.id)

            # Si hay errores, lanzar excepción
            if errores:
                raise KitComponenteValidationError(
                    mensaje="Errores en la validación de componentes",
                    solucion="; ".join(errores),
                )

            # Eliminar componentes que no están en la lista enviada
            componentes_a_eliminar = (
                set(componentes_existentes.keys()) - componentes_ids_enviados
            )
            componentes_eliminados = []
            for comp_id in componentes_a_eliminar:
                componente = componentes_existentes[comp_id]
                componente.delete()
                componentes_eliminados.append(comp_id)

            KitCostoService.sincronizar_costo_ultimo_kit(kit_id)

            # Obtener todos los componentes finales para la respuesta
            componentes_finales = []
            for componente in KitComponente.objects.filter(producto_kit_id=kit_id):
                componentes_finales.append(
                    {
                        "id": componente.id,
                        "componente_id": componente.producto_componente.id,
                        "componente_desc": componente.producto_componente.descripcion,
                        "cantidad": str(componente.cantidad),
                        "created_at": componente.created_at,
                        "updated_at": componente.updated_at,
                    }
                )

            return {
                "message": "Componentes sincronizados exitosamente",
                "data": {
                    "kit_id": producto_kit.id,
                    "kit_desc": producto_kit.descripcion,
                    "componentes": componentes_finales,
                    "resumen": {
                        "actualizados": len(componentes_actualizados),
                        "creados": len(componentes_creados),
                        "eliminados": len(componentes_eliminados),
                    },
                },
            }

        except (
            KitComponentePermissionError,
            KitComponenteNotFoundError,
            KitComponenteValidationError,
        ) as e:
            raise
        except Exception as e:
            raise KitComponenteUpdateError(
                mensaje=f"Error al sincronizar componentes: {str(e)}",
                solucion="Verifique los datos e intente nuevamente",
            )

    @staticmethod
    def delete_all(request):
        """Eliminar todos los kits"""

        try:
            result = DeleteAllService.delete_all_safe(
                model_class=KitComponente,
                user=request.user,
                permission_name="inventory.delete_KitComponente",
                model_name_plural="kits",
                request=request,
            )

            return result

        except Exception as e:
            raise KitComponenteCreateError(str(e))
