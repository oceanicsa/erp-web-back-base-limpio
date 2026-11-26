from typing import Any, Dict, List

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError, RestrictedError
from django.forms.models import model_to_dict
from django.utils.translation import gettext as _

from ewoa.inventory.errors.errores_producto import (
    ProductoDeleteError,
    ProductoNotFoundError,
)
from ewoa.inventory.models.productos import (
    PapPrecioEtiqueta,
    PapProducto,
    PapProductoCodigoBarra,
    PapProductoEtiqueta,
    PapProductoPrecio,
    PrecioEtiqueta,
    Producto,
    ProductoCodigoBarra,
    ProductoEtiqueta,
    ProductoPrecio,
)
from ewoa.inventory.serializers.productos import (
    PapProductoSerializer,
    ProductoReadSerializer,
    ProductoSerializer,
)


class ProductoPapeleraService:
    """Servicio para manejar la papelera de productos"""

    MENSAJE_PRODUCTO_EN_USO = "El Producto ya fue utilizado no es posible eliminarlo."
    SOLUCION_PRODUCTO_EN_USO = "Recomendamos dejarlo inactivo."

    @staticmethod
    def mover_a_papelera(producto: Producto, user: AbstractUser) -> Dict[str, Any]:
        """
        Mover producto a papelera con todos sus datos relacionados

        Args:
            producto: Producto a mover a papelera
            user: Usuario que realiza la acción

        Returns:
            Dict con información del producto movido a papelera
        """
        try:
            with transaction.atomic():
                producto_id = producto.id
                producto_codigo = producto.codigo
                producto_descripcion = producto.descripcion

                pap_producto = ProductoPapeleraService._crear_pap_producto(
                    producto, user
                )

                ProductoPapeleraService._mover_codigos_barra(producto, pap_producto)

                ProductoPapeleraService._mover_precios(producto, pap_producto)

                ProductoPapeleraService._mover_etiquetas_producto(
                    producto, pap_producto
                )

                producto.delete()

                return {
                    "message": "Producto movido a papelera exitosamente",
                    "data": {
                        "id": producto_id,
                        "codigo": producto_codigo,
                        "descripcion": producto_descripcion,
                        "papelera_id": pap_producto.id,
                    },
                }
        except RestrictedError as e:
            raise ProductoDeleteError(
                mensaje=ProductoPapeleraService.construir_mensaje_producto_no_eliminable(
                    e
                ),
                solucion=ProductoPapeleraService.SOLUCION_PRODUCTO_EN_USO,
            )
        except ProtectedError as e:
            raise ProductoDeleteError(
                mensaje=ProductoPapeleraService.construir_mensaje_producto_no_eliminable(
                    e
                ),
                solucion=ProductoPapeleraService.SOLUCION_PRODUCTO_EN_USO,
            )
        except IntegrityError as e:
            # Error de integridad de base de datos
            error_str = str(e)
            if hasattr(e, "__cause__") and hasattr(e.__cause__, "pgcode"):
                error_code = e.__cause__.pgcode
                if error_code == "23505":  # unique_violation
                    error_message = "Ya existe un registro en papelera con este código. El producto ya fue eliminado anteriormente."
                else:
                    error_message = (
                        f"Error de integridad al eliminar producto: {error_str}"
                    )
            else:
                error_message = f"Error de integridad al eliminar producto: {error_str}"

            raise ProductoDeleteError(
                mensaje=error_message,
                solucion="Verifique que el producto no esté siendo utilizado en otras operaciones. Si el problema persiste, contacte al administrador del sistema.",
            )
        except (TypeError, ValueError) as e:
            # Capturar errores de tipo o valor (como pasar instancia en lugar de ID)
            error_str = str(e)
            if (
                "expected a number" in error_str.lower()
                or "must be" in error_str.lower()
            ):
                # Extraer información del campo problemático
                if "Field" in error_str and "expected" in error_str:
                    # Intentar extraer el nombre del campo
                    import re

                    match = re.search(r"Field '(\w+)'", error_str)
                    if match:
                        campo = match.group(1)
                        error_message = f"Error de configuración: el campo '{campo}' espera un número (ID) pero se está pasando un objeto. Esto indica un problema en la configuración del modelo."
                    else:
                        error_message = "Error de configuración al mover producto a papelera. Un campo espera un número (ID) pero se está pasando un objeto."
                else:
                    error_message = "Error de configuración al mover producto a papelera. Verifique que los campos del modelo estén correctamente configurados."
            else:
                error_message = ProductoPapeleraService._extraer_mensaje_error_legible(
                    error_str
                )
            raise ProductoDeleteError(
                mensaje=error_message,
                solucion="Este error indica un problema de configuración en el modelo. Contacte al administrador del sistema para revisar la configuración de los campos de papelera.",
            )
        except Exception as e:
            # Capturar cualquier otro error
            error_message = ProductoPapeleraService._extraer_mensaje_error_legible(
                str(e)
            )
            raise ProductoDeleteError(
                mensaje=error_message,
                solucion="Verifique que el producto no esté siendo utilizado en otras operaciones. Si el problema persiste, contacte al administrador del sistema.",
            )

    @staticmethod
    def _eliminar_existente_en_papelera(codigo: str) -> None:
        """Eliminar producto existente en papelera con el mismo código"""
        try:
            pap_productos_existentes = PapProducto.objects.filter(codigo=codigo)
            for pap_producto in pap_productos_existentes:
                PapProductoCodigoBarra.objects.filter(producto=pap_producto.id).delete()
                try:
                    PapProductoPrecio.objects.filter(producto=pap_producto.id).delete()
                except Exception:
                    PapProductoPrecio.objects.all().delete()
                PapProductoEtiqueta.objects.filter(producto=pap_producto.id).delete()

                pap_producto.delete()
        except Exception:
            pass

    @staticmethod
    def _crear_pap_producto(producto: Producto, user: AbstractUser) -> PapProducto:
        """Crear registro en papelera principal"""

        pap_producto = PapProducto.objects.create(
            codigo=producto.codigo,
            descripcion=producto.descripcion,
            unidad_medida=producto.unidad_medida,
            grupo=producto.grupo,
            subgrupo=producto.subgrupo,
            tipo_inventario=producto.tipo_inventario,
            tarifa_iva=producto.tarifa_iva,
            tarifa_inc=producto.tarifa_inc,
            tarifa_ibua=producto.tarifa_ibua,
            referencia=producto.referencia,
            activo=producto.activo,
            maneja_existencias=producto.maneja_existencias,
            usar_en_facturacion=producto.usar_en_facturacion,
            fecha_creacion=producto.fecha_creacion,
            costo_ultimo=producto.costo_ultimo,
            contenido_mililitros=producto.contenido_mililitros,
            icui_aplica=producto.icui_aplica,
            aiu_componente=producto.aiu_componente or "Ninguno",
            aiu_suma=producto.aiu_suma,
            es_kit=producto.es_kit,
            con_impuesto_licor=producto.con_impuesto_licor,
            tipo_impuesto_licor=producto.tipo_impuesto_licor,
            grado_alcohol=producto.grado_alcohol,
            con_impuesto_cigarrillo=producto.con_impuesto_cigarrillo,
            cantidad_de_unidades=producto.cantidad_de_unidades,
            foto=producto.foto,
            producto=producto.id,
            deleted_by=user.username or str(user.id),
        )

        return pap_producto

    @staticmethod
    def _mover_codigos_barra(producto: Producto, pap_producto: PapProducto) -> None:
        """Mover códigos de barras a papelera"""
        codigos_barra = ProductoCodigoBarra.objects.filter(producto=producto)
        for codigo_barra in codigos_barra:
            PapProductoCodigoBarra.objects.create(
                codigo_barra=codigo_barra.id,
                producto=pap_producto,
                codigo_de_barra=codigo_barra.codigo_barra,
            )

    @staticmethod
    def _mover_precios(producto: Producto, pap_producto: PapProducto) -> None:
        """Mover precios a papelera"""
        precios = ProductoPrecio.objects.filter(producto=producto)
        for precio in precios:
            PapProductoPrecio.objects.create(
                producto_precio=precio.id,
                producto=pap_producto.id,
                numero_precio=precio.numero_precio,
                precio=precio.precio,
                activo=precio.activo,
            )

    @staticmethod
    def _mover_etiquetas_precios(producto: Producto, pap_producto: PapProducto) -> None:
        """Mover etiquetas de precios a papelera"""
        precios = ProductoPrecio.objects.filter(producto=producto)
        for precio in precios:
            etiquetas_precio = PrecioEtiqueta.objects.filter(
                numero_precio=precio.numero_precio
            )
            for etiqueta_precio in etiquetas_precio:
                PapPrecioEtiqueta.objects.create(
                    precio_etiqueta=etiqueta_precio.id,
                    numero_precio=etiqueta_precio.numero_precio,
                    etiqueta=etiqueta_precio.etiqueta,
                    activo=etiqueta_precio.activo,
                )

    @staticmethod
    def _mover_etiquetas_producto(
        producto: Producto, pap_producto: PapProducto
    ) -> None:
        """Mover etiquetas de producto a papelera"""
        etiquetas = producto.etiquetas.all()
        for etiqueta in etiquetas:
            PapProductoEtiqueta.objects.create(
                producto_etiqueta=etiqueta.id,
                producto=pap_producto.id,
                etiqueta=etiqueta.etiqueta,
                activo=True,
            )

    @staticmethod
    def listar_papelera():
        """Listar productos en papelera"""
        queryset = PapProducto.objects.select_related(
            "unidad_medida",
            "grupo",
            "subgrupo",
            "tipo_inventario",
            "tarifa_iva",
            "tarifa_inc",
            "tarifa_ibua",
        ).order_by("-deleted_at")

        serializer = PapProductoSerializer(queryset, many=True)
        return serializer.data

    @staticmethod
    @transaction.atomic
    def restaurar_de_papelera(pap_producto_id: int) -> Dict[str, Any]:
        """Restaurar producto desde papelera"""
        try:
            pap_producto = PapProducto.objects.get(id=pap_producto_id)

            if Producto.objects.filter(codigo=pap_producto.codigo).exists():
                raise ProductoDeleteError(
                    f"Ya existe un producto activo con el código {pap_producto.codigo}"
                )

            producto_data = model_to_dict(
                pap_producto,
                exclude=[
                    "id",
                    "created_at",
                    "updated_at",
                    "deleted_at",
                    "deleted_by",
                    "producto",
                ],
            )

            serializer = ProductoSerializer(data=producto_data)
            serializer.is_valid(raise_exception=True)
            nuevo_producto = serializer.save()

            ProductoPapeleraService._restaurar_codigos_barra(
                pap_producto, nuevo_producto
            )

            ProductoPapeleraService._restaurar_precios(pap_producto, nuevo_producto)

            ProductoPapeleraService._restaurar_etiquetas(pap_producto, nuevo_producto)

            pap_producto.delete()

            serializer = ProductoReadSerializer(nuevo_producto)

            return {
                "message": "Producto restaurado exitosamente",
                "data": serializer.data,
            }

        except PapProducto.DoesNotExist:
            raise ProductoNotFoundError(_("Producto no encontrado en papelera"))
        except Exception as e:
            raise ProductoDeleteError(f"Error al restaurar producto: {str(e)}")

    @staticmethod
    def _restaurar_codigos_barra(
        pap_producto: PapProducto, nuevo_producto: Producto
    ) -> None:
        """Restaurar códigos de barras"""
        pap_codigos = PapProductoCodigoBarra.objects.filter(producto=pap_producto.id)
        for pap_codigo in pap_codigos:
            ProductoCodigoBarra.objects.create(
                producto=nuevo_producto,
                codigo_barra=pap_codigo.codigo_de_barra,
            )

    @staticmethod
    def _restaurar_precios(pap_producto: PapProducto, nuevo_producto: Producto) -> None:
        """Restaurar precios"""
        pap_precios = PapProductoPrecio.objects.filter(producto=pap_producto.id)
        for pap_precio in pap_precios:
            ProductoPrecio.objects.create(
                producto=nuevo_producto,
                numero_precio=pap_precio.numero_precio,
                precio=pap_precio.precio,
                activo=pap_precio.activo,
            )

    @staticmethod
    def _restaurar_etiquetas(
        pap_producto: PapProducto, nuevo_producto: Producto
    ) -> None:
        """Restaurar etiquetas"""
        pap_etiquetas = PapProductoEtiqueta.objects.filter(producto=pap_producto.id)
        etiquetas_objetos = []

        for pap_etiqueta in pap_etiquetas:
            etiqueta_obj, _ = ProductoEtiqueta.objects.get_or_create(
                etiqueta=pap_etiqueta.etiqueta.upper()
            )
            etiquetas_objetos.append(etiqueta_obj)

        nuevo_producto.etiquetas.add(*etiquetas_objetos)

    @staticmethod
    @transaction.atomic
    def eliminar_definitivamente(pap_producto_id: int) -> Dict[str, Any]:
        """Eliminar definitivamente de papelera"""
        try:
            pap_producto = PapProducto.objects.get(id=pap_producto_id)
            data = {
                "id": pap_producto.id,
                "identificacion": pap_producto.codigo,
                "descripcion": pap_producto.descripcion,
            }
            pap_producto.delete()

            return {
                "message": "Papelera de Producto eliminado exitosamente",
                "data": data,
            }

        except PapProducto.DoesNotExist:
            raise ProductoNotFoundError(_("Producto no encontrado en papelera"))
        except Exception as e:
            raise ProductoDeleteError(f"Error al eliminar definitivamente: {str(e)}")

    @staticmethod
    def construir_mensaje_producto_no_eliminable(error: Exception) -> str:
        """Mensaje breve para el usuario final (sin detalle técnico de referencias)."""
        return ProductoPapeleraService.MENSAJE_PRODUCTO_EN_USO

    @staticmethod
    def _extraer_mensaje_error_legible(error_message: str) -> str:
        """
        Extrae un mensaje de error legible de un mensaje técnico.

        Args:
            error_message: Mensaje de error técnico

        Returns:
            Mensaje de error legible para el usuario
        """
        import re

        pattern = (
            r"Cannot delete some instances of model '(\w+)' because they are "
            r"referenced through restricted foreign keys:"
        )
        if re.search(pattern, error_message):
            return ProductoPapeleraService.MENSAJE_PRODUCTO_EN_USO

        mensaje_limpio = error_message
        if mensaje_limpio.startswith("Error al mover producto a papelera: "):
            mensaje_limpio = mensaje_limpio.replace(
                "Error al mover producto a papelera: ", ""
            )

        if not mensaje_limpio or mensaje_limpio.strip() == "Error al eliminar producto":
            return "Ha ocurrido un error inesperado al eliminar el producto."

        return mensaje_limpio.strip()

    @staticmethod
    @transaction.atomic
    def vaciar_papelera() -> Dict[str, Any]:
        """Vaciar toda la papelera de productos"""
        try:
            productos = PapProducto.objects.all().count()
            PapProducto.objects.all().delete()

            return {
                "message": "Papelera de Producto vaciada",
                "data": {
                    "productos_eliminados": productos,
                },
            }

        except Exception as e:
            raise ProductoDeleteError(f"Error al vaciar papelera: {str(e)}")
