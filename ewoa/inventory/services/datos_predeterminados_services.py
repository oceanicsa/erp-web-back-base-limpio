"""
Servicios para Datos Predeterminados de Productos.
"""

from typing import TYPE_CHECKING, Any, Dict

from django.db import transaction

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.errors.errores_datos_predeterminados import (
    DatosPredeterminadosNotFoundError,
    DatosPredeterminadosPermissionError,
    DatosPredeterminadosValidationError,
)
from ewoa.inventory.models.productos import TipoDeInventario
from ewoa.inventory.models.tasa_impuestos import DianTarifaInc, DianTarifaIva

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class DatosPredeterminadosService:
    """
    Servicio para manejar datos predeterminados de productos.
    """

    @staticmethod
    def validate_permissions(user: "AbstractUser", *, action: str = "update") -> None:
        """
        Validar permisos del usuario.
        """
        if action == "read":
            if not user.has_perm("inventory.view_producto"):
                raise DatosPredeterminadosPermissionError()
            return
        if not user.has_perm("inventory.change_producto"):
            raise DatosPredeterminadosPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """
        Validar campos requeridos.
        """
        required_fields = ["maneja_existencias", "usar_en_facturacion"]

        for field in required_fields:
            if field not in data or data[field] is None:
                raise DatosPredeterminadosValidationError(
                    campo=field,
                    mensaje=f"El campo {field} es requerido",
                    solucion="Proporcione un valor booleano para el campo requerido",
                )

    @staticmethod
    def validate_tipo_inventario(tipo_inventario_id: int) -> None:
        """
        Validar que el tipo de inventario exista.
        """
        if tipo_inventario_id is not None:
            try:
                TipoDeInventario.objects.get(id=tipo_inventario_id)
            except TipoDeInventario.DoesNotExist:
                raise DatosPredeterminadosNotFoundError(
                    tipo_inventario_id=tipo_inventario_id
                )

    @staticmethod
    def _guardar_tarifa_por_defecto(
        clave: str,
        campo: str,
        tarifa_id: Any,
        modelo,
    ) -> int | None:
        """Persiste la tarifa por defecto en la misma clave que usa el asistente de
        parametrización inicial, de modo que ambas pantallas comparten el valor.

        Un valor nulo borra la clave: no tener tarifa por defecto es válido.
        """
        if tarifa_id in (None, ""):
            ConfiguracionGeneral.objects.filter(configuracion=clave).delete()
            return None

        try:
            tarifa_id = int(tarifa_id)
        except (TypeError, ValueError):
            raise DatosPredeterminadosValidationError(
                campo=campo,
                mensaje=f"El campo {campo} debe ser un identificador numérico",
                solucion="Seleccione una tarifa válida de la lista",
            )

        if not modelo.objects.filter(pk=tarifa_id).exists():
            raise DatosPredeterminadosValidationError(
                campo=campo,
                mensaje=f"La tarifa indicada en {campo} no existe",
                solucion="Seleccione una tarifa válida de la lista",
            )

        ConfiguracionGeneral.objects.update_or_create(
            configuracion=clave,
            defaults={
                "valor_numero": tarifa_id,
                "valor_booleano": None,
                "valor_texto": None,
            },
        )
        return tarifa_id

    @staticmethod
    def _serializar_tarifa(
        tarifa_id: int | None,
        modelo,
        prefix: str,
    ) -> dict[str, Any]:
        if not tarifa_id:
            return {
                f"{prefix}_id": None,
                f"{prefix}_descripcion": None,
                f"{prefix}_porcentaje": None,
            }
        tarifa = modelo.objects.filter(pk=tarifa_id).first()
        if not tarifa:
            return {
                f"{prefix}_id": tarifa_id,
                f"{prefix}_descripcion": None,
                f"{prefix}_porcentaje": None,
            }
        return {
            f"{prefix}_id": tarifa.id,
            f"{prefix}_descripcion": tarifa.descripcion,
            f"{prefix}_porcentaje": str(tarifa.porcentaje),
        }

    @staticmethod
    def get_datos_predeterminados(user: "AbstractUser") -> Dict[str, Any]:
        """
        Obtener datos predeterminados de productos.
        """
        try:
            DatosPredeterminadosService.validate_permissions(user, action="read")

            # Obtener configuraciones
            configs = ConfiguracionGeneral.objects.filter(
                configuracion__in=[
                    "usar_en_facturacion",
                    "producto_default_tipo_inventario",
                    "tipo_inventario",
                ]
            )

            # Valores por defecto
            usar_en_facturacion = False
            tipo_inventario = ConfiguracionGeneral.producto_default_tipo_inventario_id()
            tipo_inventario_desc = None

            for config in configs:
                if config.configuracion == "usar_en_facturacion":
                    usar_en_facturacion = config.valor_texto

            if tipo_inventario:
                try:
                    tipo_inv_obj = TipoDeInventario.objects.get(id=tipo_inventario)
                    tipo_inventario_desc = tipo_inv_obj.descripcion
                except TipoDeInventario.DoesNotExist:
                    pass

            from ewoa.inventory.services.tarifa_iva_regimen import (
                resolver_tarifa_iva_default_id_para_productos,
            )

            tarifa_iva_id = resolver_tarifa_iva_default_id_para_productos()
            tarifa_inc_id = ConfiguracionGeneral.producto_default_tarifa_inc_id()
            maneja_existencias = (
                ConfiguracionGeneral.producto_default_maneja_existencias(default=False)
            )

            return {
                "message": "Datos predeterminados para productos",
                "data": {
                    "maneja_existencias": maneja_existencias,
                    "producto_default_maneja_existencias": maneja_existencias,
                    "usar_en_facturacion": usar_en_facturacion,
                    "tipo_inventario": tipo_inventario,
                    "tipo_inventario_desc": tipo_inventario_desc,
                    **DatosPredeterminadosService._serializar_tarifa(
                        tarifa_iva_id, DianTarifaIva, "tarifa_iva_default"
                    ),
                    **DatosPredeterminadosService._serializar_tarifa(
                        tarifa_inc_id, DianTarifaInc, "tarifa_inc_default"
                    ),
                },
            }

        except DatosPredeterminadosPermissionError:
            raise
        except Exception as e:
            raise DatosPredeterminadosValidationError(
                mensaje=f"Error al obtener datos predeterminados: {str(e)}",
                solucion="Verificar la configuración e intente nuevamente",
            )

    @staticmethod
    @transaction.atomic
    def update_datos_predeterminados(
        user: "AbstractUser", data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Actualizar datos predeterminados de productos.
        """
        try:
            DatosPredeterminadosService.validate_permissions(user)
            DatosPredeterminadosService.validate_required_fields(data)

            tipo_inventario_id = data.get("tipo_inventario")
            DatosPredeterminadosService.validate_tipo_inventario(tipo_inventario_id)

            maneja_existencias = bool(data["maneja_existencias"])
            ConfiguracionGeneral.objects.update_or_create(
                configuracion="producto_default_maneja_existencias",
                defaults={
                    "valor_booleano": maneja_existencias,
                    "valor_numero": None,
                    "valor_texto": None,
                },
            )

            ConfiguracionGeneral.objects.update_or_create(
                configuracion="usar_en_facturacion",
                defaults={"valor_texto": data["usar_en_facturacion"]},
            )

            if tipo_inventario_id is not None:
                ConfiguracionGeneral.objects.update_or_create(
                    configuracion="producto_default_tipo_inventario",
                    defaults={
                        "valor_numero": tipo_inventario_id,
                        "valor_booleano": None,
                        "valor_texto": None,
                    },
                )
            else:
                ConfiguracionGeneral.objects.filter(
                    configuracion="producto_default_tipo_inventario"
                ).delete()

            # Ausentes en el payload: la pantalla no las editó y se dejan intactas.
            tarifa_iva_id = ConfiguracionGeneral.producto_default_tarifa_iva_id()
            if "tarifa_iva_default_id" in data:
                tarifa_iva_id = DatosPredeterminadosService._guardar_tarifa_por_defecto(
                    "producto_default_tarifa_iva",
                    "tarifa_iva_default_id",
                    data.get("tarifa_iva_default_id"),
                    DianTarifaIva,
                )

            tarifa_inc_id = ConfiguracionGeneral.producto_default_tarifa_inc_id()
            if "tarifa_inc_default_id" in data:
                tarifa_inc_id = DatosPredeterminadosService._guardar_tarifa_por_defecto(
                    "producto_default_tarifa_inc",
                    "tarifa_inc_default_id",
                    data.get("tarifa_inc_default_id"),
                    DianTarifaInc,
                )

            response_data = {
                "maneja_existencias": maneja_existencias,
                "usar_en_facturacion": data["usar_en_facturacion"],
                "tipo_inventario": tipo_inventario_id,
                **DatosPredeterminadosService._serializar_tarifa(
                    tarifa_iva_id, DianTarifaIva, "tarifa_iva_default"
                ),
                **DatosPredeterminadosService._serializar_tarifa(
                    tarifa_inc_id, DianTarifaInc, "tarifa_inc_default"
                ),
            }

            return {
                "message": "Datos predeterminados registrados exitosamente",
                "data": response_data,
            }

        except (
            DatosPredeterminadosPermissionError,
            DatosPredeterminadosValidationError,
            DatosPredeterminadosNotFoundError,
        ) as e:
            raise
        except Exception as e:
            raise DatosPredeterminadosValidationError(
                mensaje=f"Error al actualizar datos predeterminados: {str(e)}",
                solucion="Verificar los datos e intente nuevamente",
            )
